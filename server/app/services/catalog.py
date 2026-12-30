"""Catalogue queries and read-model shaping for trips, departures, availability."""

from __future__ import annotations

from collections import Counter
from datetime import date, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from ..models import Departure, Review, Trip
from ..schemas import DepartureOut, TripDetail, TripSummary

CATEGORIES = ("mountains", "desert", "coast", "culture")
SORTS = ("recommended", "price_asc", "price_desc", "duration", "rating", "departure")


def _upcoming_departures(trip: Trip, today: date | None = None) -> list[Departure]:
    today = today or date.today()
    return [
        d
        for d in trip.departures
        if d.start_date >= today and d.status in ("scheduled", "guaranteed", "sold_out")
    ]


def _badge(seats: int | None) -> str | None:
    if seats is None:
        return None
    if seats == 0:
        return "Sold out"
    if seats <= 3:
        return f"{seats} spot{'s' if seats != 1 else ''} left"
    return None


def to_summary(trip: Trip, today: date | None = None) -> TripSummary:
    upcoming = _upcoming_departures(trip, today)
    next_dep = upcoming[0] if upcoming else None
    seats = next_dep.seats_left if next_dep else None
    return TripSummary(
        id=trip.id,
        slug=trip.slug,
        title=trip.title,
        destination=trip.destination,
        country=trip.country,
        category=trip.category,
        pace=trip.pace,
        seasons=trip.seasons or [],
        summary=trip.summary,
        hero_image=trip.hero_image,
        duration_days=trip.duration_days,
        max_group_size=trip.max_group_size,
        base_price_cents=next_dep.price_cents if next_dep else trip.base_price_cents,
        rating_avg=round(trip.rating_avg or 0, 2),
        rating_count=trip.rating_count or 0,
        next_departure=next_dep.start_date if next_dep else None,
        seats_left=seats,
        badge=_badge(seats),
    )


def to_detail(trip: Trip, today: date | None = None) -> TripDetail:
    summary = to_summary(trip, today)
    return TripDetail(
        **summary.model_dump(),
        description=trip.description,
        highlights=trip.highlights or [],
        includes=trip.includes or [],
        excludes=trip.excludes or [],
        itinerary=trip.itinerary or [],
        departures=[DepartureOut.model_validate(d) for d in _upcoming_departures(trip, today)],
    )


def list_trips(
    db: Session,
    *,
    q: str | None = None,
    category: str | None = None,
    pace: str | None = None,
    season: str | None = None,
    max_price_cents: int | None = None,
    min_duration: int | None = None,
    max_duration: int | None = None,
    sort: str = "recommended",
    page: int = 1,
    per_page: int = 12,
    published_only: bool = True,
) -> tuple[list[TripSummary], int, Counter]:
    stmt = select(Trip).options(selectinload(Trip.departures))
    if published_only:
        stmt = stmt.where(Trip.is_published.is_(True))
    if q:
        needle = f"%{q.strip().lower()}%"
        stmt = stmt.where(
            or_(
                func.lower(Trip.title).like(needle),
                func.lower(Trip.destination).like(needle),
                func.lower(Trip.country).like(needle),
                func.lower(Trip.summary).like(needle),
                func.lower(Trip.category).like(needle),
            )
        )
    if category and category != "all":
        stmt = stmt.where(Trip.category == category)
    if pace:
        stmt = stmt.where(Trip.pace == pace)
    if max_price_cents:
        stmt = stmt.where(Trip.base_price_cents <= max_price_cents)
    if min_duration:
        stmt = stmt.where(Trip.duration_days >= min_duration)
    if max_duration:
        stmt = stmt.where(Trip.duration_days <= max_duration)

    trips = db.execute(stmt).scalars().unique().all()

    if season:
        trips = [t for t in trips if season in (t.seasons or [])]

    summeries = [to_summary(t) for t in trips]
    if sort == "price_asc":
        summeries.sort(key=lambda s: s.base_price_cents)
    elif sort == "price_desc":
        summeries.sort(key=lambda s: -s.base_price_cents)
    elif sort == "duration":
        summeries.sort(key=lambda s: s.duration_days)
    elif sort == "rating":
        summeries.sort(key=lambda s: -s.rating_avg)
    elif sort == "departure":
        summeries.sort(key=lambda s: (s.next_departure is None, s.next_departure or date.max))
    else:
        order = {t.id: (t.sort_weight, t.title) for t in trips}
        summeries.sort(key=lambda s: order.get(s.id, (999, s.title)))

    total = len(summeries)
    start = (page - 1) * per_page
    facets = Counter({"total": total})
    for trip in trips:
        facets[f"category:{trip.category}"] += 1
        for s in trip.seasons or []:
            facets[f"season:{s}"] += 1
    return summeries[start : start + per_page], total, facets


def availability(db: Session, trip: Trip, month: str) -> tuple[list[dict], list[DepartureOut]]:
    """Day-by-day availability for a YYYY-MM month."""
    try:
        year, mon = (int(part) for part in month.split("-"))
        if not 1 <= mon <= 12:
            raise ValueError
        first = date(year, mon, 1)
    except (ValueError, AttributeError):
        raise ValueError("month must be formatted YYYY-MM") from None

    next_month = date(year + (mon == 12), 1 if mon == 12 else mon + 1, 1)
    by_date = {
        d.start_date: d
        for d in trip.departures
        if first <= d.start_date < next_month and d.status != "cancelled"
    }

    days: list[dict] = []
    cursor = first
    while cursor < next_month:
        departure = by_date.get(cursor)
        days.append(
            {
                "date": cursor,
                "available": bool(departure and departure.seats_left > 0 and departure.status != "sold_out"),
                "seats_left": departure.seats_left if departure else 0,
                "price_cents": departure.price_cents if departure else None,
                "departure_id": departure.id if departure else None,
            }
        )
        cursor += timedelta(days=1)

    departures = [
        DepartureOut.model_validate(d) for d in sorted(by_date.values(), key=lambda x: x.start_date)
    ]
    return days, departures


def recalc_trip_rating(db: Session, trip_id: str) -> None:
    stats = db.execute(
        select(func.avg(Review.rating), func.count(Review.id)).where(
            Review.trip_id == trip_id, Review.status == "published"
        )
    ).one()
    trip = db.get(Trip, trip_id)
    if trip:
        trip.rating_avg = float(stats[0] or 0)
        trip.rating_count = int(stats[1] or 0)
        db.flush()
