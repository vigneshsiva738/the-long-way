"""Inventory safety: parallel checkouts must never oversell a departure."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import select

from app.database import SessionLocal
from app.errors import SoldOutError
from app.models import Departure, User
from app.security import hash_password
from app.services.booking_service import create_booking, release_seats
from tests.conftest import API


def _make_trip_with_departure(client, admin, capacity: int) -> tuple[str, str]:
    from datetime import date, timedelta

    f"oversell-{capacity}-{date.today().toordinal()}"
    trip = client.post(
        f"{API}/admin/trips",
        headers=admin["headers"],
        json={
            "title": f"Oversell Probe {capacity}",
            "destination": "Test Range",
            "country": "Nowhere",
            "category": "mountains",
            "pace": "active",
            "seasons": ["summer"],
            "summary": "Synthetic trip used by the contention test.",
            "description": "Synthetic trip used by the contention test to prove inventory safety.",
            "hero_image": "assets/hero.jpg",
            "duration_days": 5,
            "max_group_size": capacity,
            "base_price_cents": 100000,
        },
    )
    assert trip.status_code == 201, trip.text
    trip_id = trip.json()["id"]
    start = date.today() + timedelta(days=90)
    dep = client.post(
        f"{API}/admin/trips/{trip_id}/departures",
        headers=admin["headers"],
        json={
            "start_date": str(start),
            "end_date": str(start + timedelta(days=4)),
            "price_cents": 100000,
            "capacity": capacity,
        },
    )
    assert dep.status_code == 200, dep.text
    return trip_id, dep.json()["id"]


def _attempt(trip_id: str, departure_id: str, email: str) -> bool:
    with SessionLocal() as db:
        user = db.execute(select(User).where(User.email == email)).scalar_one()
        try:
            create_booking(
                db,
                user=user,
                trip_id=trip_id,
                departure_id=departure_id,
                travellers=2,
                contact_name="Race Condition",
                contact_email=email,
                contact_phone=None,
                promo_code=None,
                notes=None,
                payment_option="full",
                idempotency_key=None,
                request_id="concurrency-test",
            )
            db.commit()
            return True
        except SoldOutError:
            db.rollback()
            return False
        except Exception:
            db.rollback()
            raise


def test_parallel_bookings_never_oversell(client, admin):
    capacity = 4  # only two 2-person bookings should fit
    trip_id, departure_id = _make_trip_with_departure(client, admin, capacity)

    emails = [f"race-{i}-{trip_id}@example.com" for i in range(10)]
    with SessionLocal() as db:
        for email in emails:
            db.add(
                User(
                    email=email,
                    password_hash=hash_password("Traveller2027!"),
                    full_name="Race Tester",
                    role="customer",
                )
            )
        db.commit()

    with ThreadPoolExecutor(max_workers=10) as pool:
        results = list(pool.map(lambda e: _attempt(trip_id, departure_id, e), emails))

    successes = sum(1 for r in results if r)
    assert successes == capacity // 2, f"expected 2 winners, got {successes}"

    with SessionLocal() as db:
        departure = db.get(Departure, departure_id)
        assert departure.seats_taken == capacity
        assert departure.seats_left == 0
        assert departure.status == "sold_out"


def test_release_seats_never_goes_negative(client, admin):
    _trip_id, departure_id = _make_trip_with_departure(client, admin, 2)
    with SessionLocal() as db:
        release_seats(db, departure_id, 5)
        db.commit()
        departure = db.get(Departure, departure_id)
        assert departure.seats_taken == 0
