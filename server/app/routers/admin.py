"""Back-office API: revenue, bookings, catalogue, promos, moderation."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime, timedelta

from fastapi import APIRouter, Query, Request, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import selectinload

from ..config import settings
from ..deps import AdminUser, DbSession, Paging
from ..errors import ConflictError, NotFoundError
from ..models import (
    AuditLog,
    Booking,
    Departure,
    NewsletterSubscriber,
    PromoCode,
    Review,
    Trip,
)
from ..schemas import (
    AdminBookingList,
    AdminBookingRow,
    DepartureCreate,
    DepartureUpdate,
    MetricsResponse,
    PromoOut,
    PromoUpsert,
    RefundRequest,
    ReviewModeration,
    ReviewOut,
    TripDetail,
    TripUpsert,
)
from ..services import booking_service, catalog
from .bookings import serialize

router = APIRouter(prefix="/admin", tags=["admin"])


def _slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")[:60]


# --------------------------------------------------------------------------- #
# Metrics
# --------------------------------------------------------------------------- #
@router.get("/metrics", response_model=MetricsResponse, summary="Revenue & operations dashboard")
def metrics(admin: AdminUser, db: DbSession):
    now = datetime.now(UTC)
    month_ago = now - timedelta(days=30)
    today = date.today()

    revenue = db.execute(
        select(func.coalesce(func.sum(Booking.total_cents), 0)).where(
            Booking.status.in_(("confirmed", "completed"))
        )
    ).scalar_one()
    revenue_30 = db.execute(
        select(func.coalesce(func.sum(Booking.total_cents), 0)).where(
            Booking.status.in_(("confirmed", "completed")), Booking.confirmed_at >= month_ago
        )
    ).scalar_one()
    refunded = db.execute(select(func.coalesce(func.sum(Booking.refund_cents), 0))).scalar_one()

    by_status = {
        row[0]: row[1]
        for row in db.execute(select(Booking.status, func.count(Booking.id)).group_by(Booking.status)).all()
    }
    bookings_30 = db.execute(
        select(func.count(Booking.id)).where(Booking.created_at >= month_ago)
    ).scalar_one()
    confirmed_30 = db.execute(
        select(func.count(Booking.id)).where(
            Booking.created_at >= month_ago, Booking.status.in_(("confirmed", "completed"))
        )
    ).scalar_one()

    seats_sold = db.execute(
        select(func.coalesce(func.sum(Booking.travellers), 0)).where(
            Booking.status.in_(("confirmed", "completed"))
        )
    ).scalar_one()
    capacity_upcoming = db.execute(
        select(func.coalesce(func.sum(Departure.capacity), 0)).where(
            Departure.start_date >= today, Departure.status != "cancelled"
        )
    ).scalar_one()
    seats_upcoming = db.execute(
        select(func.coalesce(func.sum(Departure.seats_taken), 0)).where(
            Departure.start_date >= today, Departure.status != "cancelled"
        )
    ).scalar_one()

    top_trips = [
        {"trip_id": row[0], "title": row[1], "bookings": row[2], "revenue_cents": int(row[3] or 0)}
        for row in db.execute(
            select(Trip.id, Trip.title, func.count(Booking.id), func.sum(Booking.total_cents))
            .join(Booking, Booking.trip_id == Trip.id)
            .where(Booking.status.in_(("confirmed", "completed")))
            .group_by(Trip.id, Trip.title)
            .order_by(func.sum(Booking.total_cents).desc())
            .limit(5)
        ).all()
    ]

    at_risk = [
        {
            "departure_id": d.id,
            "trip_id": d.trip_id,
            "title": d.trip.title,
            "start_date": d.start_date,
            "seats_left": d.seats_left,
            "capacity": d.capacity,
            "fill_rate": round(d.seats_taken / d.capacity, 2) if d.capacity else 0,
        }
        for d in db.execute(
            select(Departure)
            .options(selectinload(Departure.trip))
            .where(
                Departure.start_date.between(today, today + timedelta(days=60)),
                Departure.status.in_(("scheduled", "guaranteed")),
            )
        )
        .scalars()
        .all()
        if d.seats_taken / d.capacity < 0.5
    ]
    at_risk.sort(key=lambda d: d["start_date"])

    confirmed_total = by_status.get("confirmed", 0) + by_status.get("completed", 0)
    sum(by_status.values()) or 1
    newsletter = db.execute(select(func.count(NewsletterSubscriber.id))).scalar_one()
    pending_reviews = db.execute(select(func.count(Review.id)).where(Review.status == "pending")).scalar_one()

    return MetricsResponse(
        generated_at=now,
        currency=settings.currency,
        revenue_confirmed_cents=int(revenue),
        revenue_last_30_days_cents=int(revenue_30),
        refunded_cents=int(refunded),
        bookings_by_status=by_status,
        bookings_last_30_days=bookings_30,
        average_order_value_cents=int(revenue / confirmed_total) if confirmed_total else 0,
        conversion_rate=round(confirmed_30 / bookings_30, 4) if bookings_30 else 0.0,
        seats_sold=int(seats_sold),
        seats_capacity_upcoming=int(capacity_upcoming),
        occupancy_rate=round(seats_upcoming / capacity_upcoming, 4) if capacity_upcoming else 0.0,
        top_trips=top_trips,
        upcoming_departures_at_risk=at_risk[:8],
        newsletter_subscribers=int(newsletter),
        reviews_pending=int(pending_reviews),
    )


# --------------------------------------------------------------------------- #
# Bookings
# --------------------------------------------------------------------------- #
@router.get("/bookings", response_model=AdminBookingList, summary="Search all bookings")
def list_bookings(
    admin: AdminUser,
    db: DbSession,
    paging: Paging,
    status_filter: str | None = Query(None, alias="status"),
    q: str | None = Query(None, max_length=120),
    trip_id: str | None = None,
):
    stmt = select(Booking).options(
        selectinload(Booking.payments), selectinload(Booking.trip), selectinload(Booking.departure)
    )
    count_stmt = select(func.count(Booking.id))
    if status_filter:
        stmt = stmt.where(Booking.status == status_filter)
        count_stmt = count_stmt.where(Booking.status == status_filter)
    if trip_id:
        stmt = stmt.where(Booking.trip_id == trip_id)
        count_stmt = count_stmt.where(Booking.trip_id == trip_id)
    if q:
        needle = f"%{q.strip().lower()}%"
        clause = or_(
            func.lower(Booking.reference).like(needle),
            func.lower(Booking.contact_email).like(needle),
            func.lower(Booking.contact_name).like(needle),
        )
        stmt = stmt.where(clause)
        count_stmt = count_stmt.where(clause)

    total = db.execute(count_stmt).scalar_one()
    rows = (
        db.execute(stmt.order_by(Booking.created_at.desc()).limit(paging.per_page).offset(paging.offset))
        .scalars()
        .all()
    )

    items = []
    for booking in rows:
        base = serialize(booking).model_dump()
        base["user_email"] = booking.user.email if booking.user else None
        items.append(AdminBookingRow(**base))
    return AdminBookingList(items=items, total=total, page=paging.page, per_page=paging.per_page)


@router.post("/bookings/{reference}/refund", response_model=AdminBookingRow, summary="Issue a refund")
def admin_refund(request: Request, reference: str, payload: RefundRequest, admin: AdminUser, db: DbSession):
    booking = db.execute(
        select(Booking)
        .options(selectinload(Booking.payments), selectinload(Booking.trip), selectinload(Booking.departure))
        .where(Booking.reference == reference.upper())
    ).scalar_one_or_none()
    if booking is None:
        raise NotFoundError("Booking not found.")
    booking = booking_service.refund_booking(
        db,
        booking,
        amount_cents=payload.amount_cents,
        reason=payload.reason,
        actor_id=admin.id,
        request_id=getattr(request.state, "request_id", None),
    )
    db.commit()
    base = serialize(booking).model_dump()
    base["user_email"] = booking.user.email if booking.user else None
    return AdminBookingRow(**base)


@router.post("/bookings/{reference}/cancel", response_model=AdminBookingRow, summary="Cancel on behalf")
def admin_cancel(request: Request, reference: str, admin: AdminUser, db: DbSession):
    booking = db.execute(
        select(Booking)
        .options(selectinload(Booking.payments), selectinload(Booking.trip), selectinload(Booking.departure))
        .where(Booking.reference == reference.upper())
    ).scalar_one_or_none()
    if booking is None:
        raise NotFoundError("Booking not found.")
    booking = booking_service.cancel_booking(
        db,
        booking,
        reason="admin_cancelled",
        actor_id=admin.id,
        request_id=getattr(request.state, "request_id", None),
    )
    db.commit()
    base = serialize(booking).model_dump()
    base["user_email"] = booking.user.email if booking.user else None
    return AdminBookingRow(**base)


# --------------------------------------------------------------------------- #
# Catalogue
# --------------------------------------------------------------------------- #
@router.get("/trips", response_model=list[TripDetail], summary="All trips incl. unpublished")
def admin_trips(admin: AdminUser, db: DbSession):
    trips = (
        db.execute(select(Trip).options(selectinload(Trip.departures)).order_by(Trip.sort_weight, Trip.title))
        .scalars()
        .unique()
        .all()
    )
    return [catalog.to_detail(t) for t in trips]


@router.post("/trips", response_model=TripDetail, status_code=201, summary="Create a trip")
def create_trip(payload: TripUpsert, admin: AdminUser, db: DbSession):
    slug = _slugify(payload.title)
    if db.get(Trip, slug) or db.execute(select(Trip).where(Trip.slug == slug)).scalar_one_or_none():
        raise ConflictError("A trip with that title already exists.")
    trip = Trip(id=slug, slug=slug, **payload.model_dump())
    db.add(trip)
    db.add(AuditLog(actor_id=admin.id, action="trip.created", entity="trip", entity_id=trip.id, meta={}))
    db.flush()
    db.refresh(trip)
    return catalog.to_detail(trip)


@router.patch("/trips/{trip_id}", response_model=TripDetail, summary="Update a trip")
def update_trip(trip_id: str, payload: TripUpsert, admin: AdminUser, db: DbSession):
    trip = db.get(Trip, trip_id)
    if trip is None:
        raise NotFoundError("Trip not found.")
    for field, value in payload.model_dump().items():
        setattr(trip, field, value)
    db.add(AuditLog(actor_id=admin.id, action="trip.updated", entity="trip", entity_id=trip.id, meta={}))
    db.flush()
    db.refresh(trip)
    return catalog.to_detail(trip)


@router.delete("/trips/{trip_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Unpublish a trip")
def unpublish_trip(trip_id: str, admin: AdminUser, db: DbSession):
    trip = db.get(Trip, trip_id)
    if trip is None:
        raise NotFoundError("Trip not found.")
    trip.is_published = False
    db.add(AuditLog(actor_id=admin.id, action="trip.unpublished", entity="trip", entity_id=trip.id, meta={}))
    db.flush()


@router.post("/trips/{trip_id}/departures", summary="Add a departure")
def add_departure(trip_id: str, payload: DepartureCreate, admin: AdminUser, db: DbSession):
    trip = db.get(Trip, trip_id)
    if trip is None:
        raise NotFoundError("Trip not found.")
    if payload.end_date < payload.start_date:
        raise ConflictError("End date must be on or after the start date.")
    if payload.start_date <= date.today():
        raise ConflictError("Departures must start in the future.")
    existing = db.execute(
        select(Departure).where(Departure.trip_id == trip_id, Departure.start_date == payload.start_date)
    ).scalar_one_or_none()
    if existing:
        raise ConflictError("A departure already exists on that date.")
    departure = Departure(trip_id=trip_id, **payload.model_dump())
    db.add(departure)
    db.flush()
    return catalog.DepartureOut.model_validate(departure)


@router.patch("/departures/{departure_id}", summary="Update a departure")
def update_departure(departure_id: str, payload: DepartureUpdate, admin: AdminUser, db: DbSession):
    departure = db.get(Departure, departure_id)
    if departure is None:
        raise NotFoundError("Departure not found.")
    data = payload.model_dump(exclude_unset=True)
    if "capacity" in data and data["capacity"] < departure.seats_taken:
        raise ConflictError(f"Capacity can’t be lower than {departure.seats_taken} seats already booked.")
    for field, value in data.items():
        setattr(departure, field, value)
    db.flush()
    return catalog.DepartureOut.model_validate(departure)


@router.delete(
    "/departures/{departure_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Cancel a departure and refund its bookings",
)
def cancel_departure(departure_id: str, admin: AdminUser, db: DbSession):
    departure = db.get(Departure, departure_id)
    if departure is None:
        raise NotFoundError("Departure not found.")
    active = (
        db.execute(
            select(Booking)
            .options(
                selectinload(Booking.payments), selectinload(Booking.trip), selectinload(Booking.departure)
            )
            .where(Booking.departure_id == departure_id, Booking.status.in_(("pending", "confirmed")))
        )
        .scalars()
        .all()
    )
    for booking in active:
        booking_service.cancel_booking(db, booking, reason="departure_cancelled", actor_id=admin.id)
    departure.status = "cancelled"
    db.flush()


# --------------------------------------------------------------------------- #
# Promo codes
# --------------------------------------------------------------------------- #
@router.get("/promos", response_model=list[PromoOut], summary="List promo codes")
def list_promos(admin: AdminUser, db: DbSession):
    return [PromoOut.model_validate(p) for p in db.execute(select(PromoCode)).scalars().all()]


@router.post("/promos", response_model=PromoOut, status_code=201, summary="Create a promo code")
def create_promo(payload: PromoUpsert, admin: AdminUser, db: DbSession):
    code = payload.code.strip().upper()
    if db.get(PromoCode, code):
        raise ConflictError("That promo code already exists.")
    if payload.kind == "percent" and payload.value > 10000:
        raise ConflictError("Percentage discounts are expressed in basis points (max 10000).")
    promo = PromoCode(**{**payload.model_dump(), "code": code})
    db.add(promo)
    db.flush()
    return PromoOut.model_validate(promo)


@router.patch("/promos/{code}", response_model=PromoOut, summary="Update a promo code")
def update_promo(code: str, payload: PromoUpsert, admin: AdminUser, db: DbSession):
    promo = db.get(PromoCode, code.upper())
    if promo is None:
        raise NotFoundError("Promo code not found.")
    for field, value in payload.model_dump(exclude={"code"}).items():
        setattr(promo, field, value)
    db.flush()
    return PromoOut.model_validate(promo)


# --------------------------------------------------------------------------- #
# Reviews & maintenance
# --------------------------------------------------------------------------- #
@router.get("/reviews", response_model=list[ReviewOut], summary="Moderation queue")
def review_queue(
    admin: AdminUser,
    db: DbSession,
    status_filter: str = Query("pending", alias="status", pattern="^(pending|published|rejected|all)$"),
):
    stmt = select(Review).order_by(Review.created_at.desc()).limit(100)
    if status_filter != "all":
        stmt = stmt.where(Review.status == status_filter)
    rows = db.execute(stmt).scalars().all()
    return [
        ReviewOut(
            id=r.id,
            rating=r.rating,
            title=r.title,
            body=r.body,
            status=r.status,
            verified=r.verified,
            created_at=r.created_at,
            author_name=r.user.full_name if r.user else None,
            trip_title=r.trip.title if r.trip else None,
        )
        for r in rows
    ]


@router.patch("/reviews/{review_id}", response_model=ReviewOut, summary="Publish or reject a review")
def moderate_review(review_id: str, payload: ReviewModeration, admin: AdminUser, db: DbSession):
    review = db.get(Review, review_id)
    if review is None:
        raise NotFoundError("Review not found.")
    review.status = payload.status
    db.flush()
    catalog.recalc_trip_rating(db, review.trip_id)
    return ReviewOut(
        id=review.id,
        rating=review.rating,
        title=review.title,
        body=review.body,
        status=review.status,
        verified=review.verified,
        created_at=review.created_at,
        author_name=review.user.full_name if review.user else None,
        trip_title=review.trip.title if review.trip else None,
    )


@router.post("/maintenance/expire-holds", summary="Release seats for expired holds")
def expire_holds(admin: AdminUser, db: DbSession):
    expired = booking_service.expire_stale_holds(db)
    completed = booking_service.complete_past_departures(db)
    return {"expired_bookings": expired, "completed_bookings": completed}


@router.get("/newsletter/subscribers", summary="Newsletter export")
def subscribers(admin: AdminUser, db: DbSession, limit: int = Query(200, ge=1, le=1000)):
    rows = (
        db.execute(select(NewsletterSubscriber).order_by(NewsletterSubscriber.created_at.desc()).limit(limit))
        .scalars()
        .all()
    )
    return [
        {
            "email": r.email,
            "source": r.source,
            "confirmed": r.confirmed,
            "created_at": r.created_at,
            "unsubscribed_at": r.unsubscribed_at,
        }
        for r in rows
    ]


@router.get("/audit", summary="Recent audit trail")
def audit(admin: AdminUser, db: DbSession, limit: int = Query(100, ge=1, le=500)):
    rows = db.execute(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit)).scalars().all()
    return [
        {
            "action": r.action,
            "entity": r.entity,
            "entity_id": r.entity_id,
            "actor_id": r.actor_id,
            "meta": r.meta,
            "at": r.created_at,
        }
        for r in rows
    ]
