"""Admin surface: access control, metrics, catalogue CRUD, refunds, moderation."""

from __future__ import annotations

from datetime import date, timedelta

from tests.conftest import API, first_bookable_trip


def test_admin_endpoints_reject_customers(client, customer):
    for path in ("/admin/metrics", "/admin/bookings", "/admin/trips", "/admin/promos"):
        response = client.get(f"{API}{path}", headers=customer["headers"])
        assert response.status_code == 403, path
        assert response.json()["error"]["code"] == "forbidden"


def test_admin_endpoints_reject_anonymous(client):
    assert client.get(f"{API}/admin/metrics").status_code == 401


def test_metrics_shape(client, admin):
    body = client.get(f"{API}/admin/metrics", headers=admin["headers"]).json()
    assert body["currency"] == "USD"
    assert body["revenue_confirmed_cents"] >= 0
    assert "by_status" not in body
    assert isinstance(body["bookings_by_status"], dict)
    assert 0 <= body["occupancy_rate"] <= 1
    assert isinstance(body["top_trips"], list)
    assert isinstance(body["upcoming_departures_at_risk"], list)


def test_admin_booking_search(client, admin, customer):
    trip, departure = first_bookable_trip(client, travellers=1)
    created = client.post(
        f"{API}/bookings",
        headers=customer["headers"],
        json={
            "trip_id": trip["id"],
            "departure_id": departure["id"],
            "travellers": 1,
            "contact_name": "Admin Search",
            "contact_email": customer["email"],
        },
    ).json()
    reference = created["booking"]["reference"]

    found = client.get(f"{API}/admin/bookings?q={reference}", headers=admin["headers"]).json()
    assert found["total"] == 1
    assert found["items"][0]["reference"] == reference
    assert found["items"][0]["user_email"] == customer["email"]

    pending = client.get(f"{API}/admin/bookings?status=pending", headers=admin["headers"]).json()
    assert all(item["status"] == "pending" for item in pending["items"])


def test_admin_refund(client, admin, customer):
    trip, departure = first_bookable_trip(client, travellers=1)
    created = client.post(
        f"{API}/bookings",
        headers=customer["headers"],
        json={
            "trip_id": trip["id"],
            "departure_id": departure["id"],
            "travellers": 1,
            "contact_name": "Goodwill Case",
            "contact_email": customer["email"],
        },
    ).json()
    reference = created["booking"]["reference"]
    client.post(
        f"{API}/bookings/{reference}/payments/{created['payment']['id']}/confirm",
        headers=customer["headers"],
        json={"payment_method": "card"},
    )

    partial = client.post(
        f"{API}/admin/bookings/{reference}/refund",
        headers=admin["headers"],
        json={"amount_cents": 10000, "reason": "goodwill"},
    )
    assert partial.status_code == 200, partial.text
    assert partial.json()["refund_cents"] == 10000
    assert partial.json()["payment_status"] == "partially_refunded"

    rest = client.post(f"{API}/admin/bookings/{reference}/refund", headers=admin["headers"], json={})
    assert rest.status_code == 200
    assert rest.json()["payment_status"] == "refunded"

    again = client.post(f"{API}/admin/bookings/{reference}/refund", headers=admin["headers"], json={})
    assert again.status_code == 409


def test_admin_trip_and_departure_lifecycle(client, admin):
    created = client.post(
        f"{API}/admin/trips",
        headers=admin["headers"],
        json={
            "title": "Test Journey Alpha",
            "destination": "Far Away",
            "country": "Iceland",
            "category": "coast",
            "pace": "wild",
            "seasons": ["summer"],
            "summary": "A synthetic journey.",
            "description": "A synthetic journey created by the test suite for CRUD coverage.",
            "hero_image": "assets/iceland.jpg",
            "duration_days": 6,
            "max_group_size": 8,
            "base_price_cents": 250000,
        },
    )
    assert created.status_code == 201, created.text
    trip = created.json()
    assert trip["slug"] == "test-journey-alpha"
    assert trip["departures"] == []

    duplicate = client.post(
        f"{API}/admin/trips",
        headers=admin["headers"],
        json={
            "title": "Test Journey Alpha",
            "destination": "Far Away",
            "country": "Iceland",
            "category": "coast",
            "pace": "wild",
            "seasons": ["summer"],
            "summary": "A synthetic journey.",
            "description": "A synthetic journey created by the test suite for CRUD coverage.",
            "hero_image": "assets/iceland.jpg",
            "duration_days": 6,
            "max_group_size": 8,
            "base_price_cents": 250000,
        },
    )
    assert duplicate.status_code == 409

    start = date.today() + timedelta(days=45)
    departure = client.post(
        f"{API}/admin/trips/{trip['id']}/departures",
        headers=admin["headers"],
        json={
            "start_date": str(start),
            "end_date": str(start + timedelta(days=5)),
            "price_cents": 260000,
            "capacity": 8,
            "status": "guaranteed",
        },
    )
    assert departure.status_code == 200, departure.text
    departure_id = departure.json()["id"]

    patched = client.patch(
        f"{API}/admin/departures/{departure_id}", headers=admin["headers"], json={"capacity": 10}
    )
    assert patched.status_code == 200
    assert patched.json()["capacity"] == 10
    assert patched.json()["seats_left"] == 10

    past = client.post(
        f"{API}/admin/trips/{trip['id']}/departures",
        headers=admin["headers"],
        json={
            "start_date": str(date.today() - timedelta(days=5)),
            "end_date": str(date.today()),
            "price_cents": 1000,
            "capacity": 4,
        },
    )
    assert past.status_code == 409

    detail = client.get(f"{API}/trips/{trip['slug']}").json()
    assert detail["title"] == "Test Journey Alpha"
    assert len(detail["departures"]) == 1

    assert client.delete(f"{API}/admin/trips/{trip['id']}", headers=admin["headers"]).status_code == 204
    assert client.get(f"{API}/trips/{trip['slug']}").status_code == 404


def test_admin_cannot_shrink_below_sold_seats(client, admin, customer):
    trip = client.get(f"{API}/trips/azores").json()
    departure = trip["departures"][0]
    created = client.post(
        f"{API}/bookings",
        headers=customer["headers"],
        json={
            "trip_id": trip["id"],
            "departure_id": departure["id"],
            "travellers": 2,
            "contact_name": "Capacity Case",
            "contact_email": customer["email"],
        },
    )
    assert created.status_code == 201
    response = client.patch(
        f"{API}/admin/departures/{departure['id']}", headers=admin["headers"], json={"capacity": 1}
    )
    assert response.status_code == 409


def test_promo_crud(client, admin):
    code = "SPRINGTEST"
    created = client.post(
        f"{API}/admin/promos",
        headers=admin["headers"],
        json={
            "code": code,
            "kind": "percent",
            "value": 1500,
            "min_subtotal_cents": 0,
            "max_uses": 10,
        },
    )
    assert created.status_code == 201, created.text
    assert created.json()["code"] == code

    duplicate = client.post(
        f"{API}/admin/promos",
        headers=admin["headers"],
        json={
            "code": code,
            "kind": "percent",
            "value": 1000,
        },
    )
    assert duplicate.status_code == 409

    disabled = client.patch(
        f"{API}/admin/promos/{code}",
        headers=admin["headers"],
        json={
            "code": code,
            "kind": "percent",
            "value": 1500,
            "is_active": False,
        },
    )
    assert disabled.status_code == 200
    assert disabled.json()["is_active"] is False

    listings = client.get(f"{API}/admin/promos", headers=admin["headers"]).json()
    assert any(p["code"] == code for p in listings)


def test_review_moderation_publishes_and_updates_rating(client, admin, customer):
    trip, departure = first_bookable_trip(client, travellers=1)
    created = client.post(
        f"{API}/bookings",
        headers=customer["headers"],
        json={
            "trip_id": trip["id"],
            "departure_id": departure["id"],
            "travellers": 1,
            "contact_name": "Review Writer",
            "contact_email": customer["email"],
        },
    ).json()
    reference = created["booking"]["reference"]
    client.post(
        f"{API}/bookings/{reference}/payments/{created['payment']['id']}/confirm",
        headers=customer["headers"],
        json={"payment_method": "card"},
    )

    review = client.post(
        f"{API}/reviews",
        headers=customer["headers"],
        json={
            "booking_reference": reference,
            "rating": 5,
            "title": "Genuinely worth it",
            "body": "Small group, real guide, and the itinerary flexed when weather changed. Would book again.",
        },
    )
    assert review.status_code == 201, review.text
    assert review.json()["status"] == "pending"

    duplicate = client.post(
        f"{API}/reviews",
        headers=customer["headers"],
        json={
            "booking_reference": reference,
            "rating": 4,
            "title": "Second go",
            "body": "Trying to review the same booking twice should be refused by the API.",
        },
    )
    assert duplicate.status_code == 409

    queue = client.get(f"{API}/admin/reviews?status=pending", headers=admin["headers"]).json()
    assert any(r["id"] == review.json()["id"] for r in queue)

    published = client.patch(
        f"{API}/admin/reviews/{review.json()['id']}", headers=admin["headers"], json={"status": "published"}
    )
    assert published.status_code == 200
    assert published.json()["status"] == "published"

    detail = client.get(f"{API}/trips/{trip['slug']}").json()
    assert detail["rating_count"] >= 1
    assert detail["rating_avg"] > 0


def test_maintenance_endpoints(client, admin):
    response = client.post(f"{API}/admin/maintenance/expire-holds", headers=admin["headers"])
    assert response.status_code == 200
    assert set(response.json()) == {"expired_bookings", "completed_bookings"}


def test_audit_trail_records_actions(client, admin):
    rows = client.get(f"{API}/admin/audit", headers=admin["headers"]).json()
    actions = {row["action"] for row in rows}
    assert actions & {"booking.created", "user.registered", "trip.created"}
