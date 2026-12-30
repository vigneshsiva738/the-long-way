"""Public catalogue: search, detail, availability, reviews, price quotes."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Query, Request, Response, status
from sqlalchemy import select

from ..config import settings
from ..deps import CurrentUser, DbSession, Paging
from ..errors import AppError, ConflictError, NotFoundError
from ..models import Booking, Review, Trip
from ..ratelimit import limiter
from ..schemas import (
    AvailabilityResponse,
    PriceBreakdown,
    QuoteRequest,
    ReviewCreate,
    ReviewOut,
    TripDetail,
    TripListResponse,
)
from ..services import catalog
from ..services.pricing import quote as build_quote

router = APIRouter(tags=["catalogue"])


def _get_trip(db, slug: str, *, published_only: bool = True) -> Trip:
    trip = db.execute(select(Trip).where(Trip.slug == slug)).scalar_one_or_none()
    if trip is None or (published_only and not trip.is_published):
        raise NotFoundError("That journey doesn’t exist.")
    return trip


@router.get("/trips", response_model=TripListResponse, summary="Search the journey catalogue")
def list_trips(
    db: DbSession,
    paging: Paging,
    q: str | None = Query(None, max_length=120, description="Free-text search"),
    category: str | None = Query(None, pattern="^(all|mountains|desert|coast|culture)$"),
    pace: str | None = Query(None, pattern="^(slow|active|wild)$"),
    season: str | None = Query(None, pattern="^(spring|summer|autumn|winter)$"),
    max_price_cents: int | None = Query(None, ge=0),
    min_duration: int | None = Query(None, ge=1, le=60),
    max_duration: int | None = Query(None, ge=1, le=60),
    sort: str = Query(
        "recommended", pattern="^(recommended|price_asc|price_desc|duration|rating|departure)$"
    ),
):
    items, total, facets = catalog.list_trips(
        db,
        q=q,
        category=category,
        pace=pace,
        season=season,
        max_price_cents=max_price_cents,
        min_duration=min_duration,
        max_duration=max_duration,
        sort=sort,
        page=paging.page,
        per_page=paging.per_page,
    )
    return TripListResponse(
        items=items,
        total=total,
        page=paging.page,
        per_page=paging.per_page,
        pages=max(1, -(-total // paging.per_page)),
        facets={
            "categories": {c: facets.get(f"category:{c}", 0) for c in catalog.CATEGORIES},
            "seasons": {s: facets.get(f"season:{s}", 0) for s in ("spring", "summer", "autumn", "winter")},
        },
    )


@router.get("/trips/{slug}", response_model=TripDetail, summary="Journey detail incl. departures")
def trip_detail(slug: str, db: DbSession):
    return catalog.to_detail(_get_trip(db, slug))


@router.get(
    "/trips/{slug}/availability",
    response_model=AvailabilityResponse,
    summary="Month-by-month seat availability",
)
def trip_availability(
    slug: str,
    db: DbSession,
    month: str = Query(default="", description="YYYY-MM; defaults to the current month"),
):
    trip = _get_trip(db, slug)
    if not month:
        month = date.today().strftime("%Y-%m")
    try:
        days, departures = catalog.availability(db, trip, month)
    except ValueError as exc:
        raise AppError(str(exc), code="bad_request", status_code=400) from None
    return AvailabilityResponse(trip_id=trip.id, month=month, days=days, departures=departures)


@router.get("/trips/{slug}/reviews", response_model=list[ReviewOut], summary="Published reviews")
def trip_reviews(slug: str, db: DbSession, limit: int = Query(10, ge=1, le=50)):
    trip = _get_trip(db, slug)
    rows = (
        db.execute(
            select(Review)
            .where(Review.trip_id == trip.id, Review.status == "published")
            .order_by(Review.created_at.desc())
            .limit(limit)
        )
        .scalars()
        .all()
    )
    return [
        ReviewOut(
            id=r.id,
            rating=r.rating,
            title=r.title,
            body=r.body,
            status=r.status,
            verified=r.verified,
            created_at=r.created_at,
            author_name=(
                r.user.full_name.split(" ")[0]
                + " "
                + (r.user.full_name.split(" ")[1][:1] + "." if len(r.user.full_name.split(" ")) > 1 else "")
            ).strip(),
            trip_title=trip.title,
        )
        for r in rows
    ]


@router.post(
    "/reviews",
    response_model=ReviewOut,
    status_code=status.HTTP_201_CREATED,
    summary="Review a journey you booked (verified purchase only)",
)
def create_review(payload: ReviewCreate, user: CurrentUser, db: DbSession):
    booking = db.execute(
        select(Booking).where(Booking.reference == payload.booking_reference.strip().upper())
    ).scalar_one_or_none()
    if booking is None or booking.user_id != user.id:
        raise NotFoundError("We can’t find that booking on your account.")
    if booking.status not in {"confirmed", "completed"}:
        raise ConflictError("Only travellers with a confirmed booking can review this journey.")
    existing = db.execute(select(Review).where(Review.booking_id == booking.id)).scalar_one_or_none()
    if existing:
        raise ConflictError("You’ve already reviewed this journey.")

    review = Review(
        trip_id=booking.trip_id,
        user_id=user.id,
        booking_id=booking.id,
        rating=payload.rating,
        title=payload.title.strip(),
        body=payload.body.strip(),
        status="pending",
        verified=True,
    )
    db.add(review)
    db.commit()
    trip = db.get(Trip, booking.trip_id)
    return ReviewOut(
        id=review.id,
        rating=review.rating,
        title=review.title,
        body=review.body,
        status=review.status,
        verified=review.verified,
        created_at=review.created_at,
        author_name=user.full_name,
        trip_title=trip.title if trip else None,
    )


@router.post("/quotes", response_model=PriceBreakdown, summary="Price a booking before committing")
@limiter.limit(settings.rate_limit_public)
def create_quote(request: Request, response: Response, payload: QuoteRequest, db: DbSession):
    trip = (
        db.get(Trip, payload.trip_id)
        or db.execute(select(Trip).where(Trip.slug == payload.trip_id)).scalar_one_or_none()
    )
    if trip is None:
        raise NotFoundError("That journey doesn’t exist.")
    departure = next((d for d in trip.departures if d.id == payload.departure_id), None)
    if departure is None:
        raise NotFoundError("That departure doesn’t exist for this journey.")
    return PriceBreakdown(**build_quote(db, trip, departure, payload.travellers, payload.promo_code))


@router.get("/promo/{code}", summary="Validate a promo code against a journey")
def validate_promo(code: str, trip_id: str, travellers: int = 1, db: DbSession = None):
    trip = db.get(Trip, trip_id)
    if trip is None:
        raise NotFoundError("That journey doesn’t exist.")
    upcoming = next(
        (d for d in trip.departures if d.start_date >= date.today() and d.status != "cancelled"), None
    )
    if upcoming is None:
        raise NotFoundError("No upcoming departures to price.")
    return PriceBreakdown(**build_quote(db, trip, upcoming, travellers, code))
