"""Booking engine: quotes, holds, payment, cancellation, refunds, idempotency."""

from __future__ import annotations

import uuid

from tests.conftest import API, first_bookable_trip, register


def _booking_payload(trip: dict, departure: dict, **overrides) -> dict:
    payload = {
        "trip_id": trip["id"],
        "departure_id": departure["id"],
        "travellers": 2,
        "contact_name": "Riley Traveller",
        "contact_email": "riley@example.com",
        "contact_phone": "+1 415 555 0100",
    }
    payload.update(overrides)
    return payload


def test_quote_matches_booking_totals(client, customer):
    trip, departure = first_bookable_trip(client, travellers=2)
    quote = client.post(
        f"{API}/quotes",
        json={
            "trip_id": trip["id"],
            "departure_id": departure["id"],
            "travellers": 2,
        },
    ).json()
    assert quote["subtotal_cents"] == departure["price_cents"] * 2
    assert quote["tax_cents"] == round(quote["subtotal_cents"] * 0.08)
    assert quote["total_cents"] == quote["subtotal_cents"] + quote["tax_cents"]
    assert quote["deposit_cents"] == round(quote["total_cents"] * 0.20)
    assert quote["seats_left"] == departure["seats_left"]

    created = client.post(
        f"{API}/bookings", headers=customer["headers"], json=_booking_payload(trip, departure)
    )
    assert created.status_code == 201, created.text
    booking = created.json()["booking"]
    assert booking["total_cents"] == quote["total_cents"]
    assert booking["status"] == "pending"
    assert booking["reference"].startswith("TLW-")
    assert booking["hold_expires_at"] is not None


def test_booking_holds_seats_and_payment_confirms(client, customer):
    trip, departure = first_bookable_trip(client, travellers=3)
    before = departure["seats_left"]
    created = client.post(
        f"{API}/bookings", headers=customer["headers"], json=_booking_payload(trip, departure, travellers=3)
    ).json()

    after = client.get(f"{API}/trips/{trip['slug']}").json()
    departure_now = next(d for d in after["departures"] if d["id"] == departure["id"])
    assert departure_now["seats_left"] == before - 3

    booking, payment = created["booking"], created["payment"]
    assert payment["status"] == "requires_payment"
    assert payment["client_secret"]

    confirm = client.post(
        f"{API}/bookings/{booking['reference']}/payments/{payment['id']}/confirm",
        headers=customer["headers"],
        json={"payment_method": "card", "simulate": "success"},
    )
    assert confirm.status_code == 200, confirm.text
    confirmed = confirm.json()["booking"]
    assert confirmed["status"] == "confirmed"
    assert confirmed["payment_status"] == "paid"
    assert confirmed["confirmed_at"] is not None
    assert confirmed["payments"][0]["status"] == "succeeded"

    mine = client.get(f"{API}/bookings", headers=customer["headers"]).json()
    assert any(b["reference"] == booking["reference"] for b in mine)


def test_declined_card_leaves_booking_payable(client, customer):
    trip, departure = first_bookable_trip(client, travellers=1)
    created = client.post(
        f"{API}/bookings", headers=customer["headers"], json=_booking_payload(trip, departure, travellers=1)
    ).json()
    response = client.post(
        f"{API}/bookings/{created['booking']['reference']}/payments/{created['payment']['id']}/confirm",
        headers=customer["headers"],
        json={"payment_method": "card", "simulate": "decline"},
    )
    assert response.status_code == 402
    assert response.json()["error"]["code"] == "payment_failed"

    fetched = client.get(
        f"{API}/bookings/{created['booking']['reference']}", headers=customer["headers"]
    ).json()
    assert fetched["status"] == "pending"
    assert fetched["payment_status"] == "failed"


def test_idempotency_key_prevents_double_booking(client, customer):
    trip, departure = first_bookable_trip(client, travellers=2)
    key = f"key-{uuid.uuid4().hex[:12]}"
    headers = {**customer["headers"], "Idempotency-Key": key}
    payload = _booking_payload(trip, departure)
    first = client.post(f"{API}/bookings", headers=headers, json=payload)
    second = client.post(f"{API}/bookings", headers=headers, json=payload)
    assert first.status_code == second.status_code == 201
    assert first.json()["booking"]["reference"] == second.json()["booking"]["reference"]

    seats_after = next(
        d
        for d in client.get(f"{API}/trips/{trip['slug']}").json()["departures"]
        if d["id"] == departure["id"]
    )["seats_left"]
    assert seats_after == departure["seats_left"] - 2, "seats must only be held once"


def test_cannot_book_more_seats_than_available(client, customer):
    trip, departure = first_bookable_trip(client, travellers=1)
    response = client.post(
        f"{API}/bookings",
        headers=customer["headers"],
        json=_booking_payload(trip, departure, travellers=departure["seats_left"] + 1),
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "insufficient_availability"


def test_cancel_far_out_gets_full_refund(client, customer):
    detail = client.get(f"{API}/trips/patagonia").json()
    far = max(detail["departures"], key=lambda d: d["start_date"])
    assert far["seats_left"] >= 1
    created = client.post(
        f"{API}/bookings", headers=customer["headers"], json=_booking_payload(detail, far, travellers=1)
    ).json()
    client.post(
        f"{API}/bookings/{created['booking']['reference']}/payments/{created['payment']['id']}/confirm",
        headers=customer["headers"],
        json={"payment_method": "card"},
    )

    cancelled = client.post(
        f"{API}/bookings/{created['booking']['reference']}/cancel",
        headers=customer["headers"],
        json={"reason": "Change of plans"},
    )
    assert cancelled.status_code == 200, cancelled.text
    booking = cancelled.json()
    assert booking["status"] == "cancelled"
    assert booking["refund_cents"] == booking["total_cents"]
    assert booking["payment_status"] == "refunded"
    assert booking["payments"][0]["refunded_cents"] == booking["payments"][0]["amount_cents"]

    restored = next(
        d for d in client.get(f"{API}/trips/patagonia").json()["departures"] if d["id"] == far["id"]
    )
    assert restored["seats_left"] == far["seats_left"], "seats must return to inventory"


def test_cancel_inside_60_days_gets_partial_refund(client, customer):
    detail = client.get(f"{API}/trips/iceland").json()
    # nearest seeded departure is ~40 days out -> the 30-59 day band (50 %)
    soon = min(detail["departures"], key=lambda d: d["start_date"])
    created = client.post(
        f"{API}/bookings", headers=customer["headers"], json=_booking_payload(detail, soon, travellers=1)
    ).json()
    client.post(
        f"{API}/bookings/{created['booking']['reference']}/payments/{created['payment']['id']}/confirm",
        headers=customer["headers"],
        json={"payment_method": "card"},
    )
    cancelled = client.post(
        f"{API}/bookings/{created['booking']['reference']}/cancel", headers=customer["headers"], json={}
    ).json()
    total = created["booking"]["total_cents"]
    assert cancelled["refund_cents"] == total // 2
    assert cancelled["payment_status"] == "partially_refunded"


def test_double_cancel_is_rejected(client, customer):
    trip, departure = first_bookable_trip(client, travellers=1)
    created = client.post(
        f"{API}/bookings", headers=customer["headers"], json=_booking_payload(trip, departure, travellers=1)
    ).json()
    reference = created["booking"]["reference"]
    assert (
        client.post(f"{API}/bookings/{reference}/cancel", headers=customer["headers"], json={}).status_code
        == 200
    )
    again = client.post(f"{API}/bookings/{reference}/cancel", headers=customer["headers"], json={})
    assert again.status_code == 409


def test_other_users_cannot_read_your_booking(client, customer):
    trip, departure = first_bookable_trip(client, travellers=1)
    created = client.post(
        f"{API}/bookings", headers=customer["headers"], json=_booking_payload(trip, departure, travellers=1)
    ).json()
    other = register(client)
    response = client.get(
        f"{API}/bookings/{created['booking']['reference']}",
        headers={"Authorization": f"Bearer {other['access_token']}"},
    )
    assert response.status_code == 403


def test_promo_code_discount_and_limits(client, customer):
    trip, departure = first_bookable_trip(client, travellers=2)
    quote = client.post(
        f"{API}/quotes",
        json={
            "trip_id": trip["id"],
            "departure_id": departure["id"],
            "travellers": 2,
            "promo_code": "LONGWAY10",
        },
    ).json()
    assert quote["discount_cents"] > 0
    assert quote["promo_code"] == "LONGWAY10"
    assert quote["total_cents"] == quote["subtotal_cents"] - quote["discount_cents"] + quote["tax_cents"]

    bogus = client.post(
        f"{API}/quotes",
        json={
            "trip_id": trip["id"],
            "departure_id": departure["id"],
            "travellers": 2,
            "promo_code": "FREEFORALL",
        },
    )
    assert bogus.status_code == 422
    assert bogus.json()["error"]["code"] == "promo_invalid"


def test_promo_restricted_to_trips(client):
    jap = client.get(f"{API}/trips/japan").json()
    dep = jap["departures"][0]
    ok = client.post(
        f"{API}/quotes",
        json={
            "trip_id": jap["id"],
            "departure_id": dep["id"],
            "travellers": 2,
            "promo_code": "FIELDNOTES50",
        },
    )
    assert ok.status_code == 200

    pat = client.get(f"{API}/trips/patagonia").json()
    pat_dep = pat["departures"][0]
    blocked = client.post(
        f"{API}/quotes",
        json={
            "trip_id": pat["id"],
            "departure_id": pat_dep["id"],
            "travellers": 2,
            "promo_code": "FIELDNOTES50",
        },
    )
    assert blocked.status_code == 422


def test_receipt_and_emails(client, customer):
    trip, departure = first_bookable_trip(client, travellers=1)
    created = client.post(
        f"{API}/bookings", headers=customer["headers"], json=_booking_payload(trip, departure, travellers=1)
    ).json()
    reference = created["booking"]["reference"]
    client.post(
        f"{API}/bookings/{reference}/payments/{created['payment']['id']}/confirm",
        headers=customer["headers"],
        json={"payment_method": "card"},
    )

    receipt = client.get(f"{API}/bookings/{reference}/receipt", headers=customer["headers"]).json()
    assert receipt["total_cents"] == created["booking"]["total_cents"]
    assert receipt["paid_cents"] == created["booking"]["total_cents"]
    assert any("Tax" in line["description"] for line in receipt["lines"])

    emails = client.get(f"{API}/bookings/{reference}/emails", headers=customer["headers"]).json()
    templates = {mail["template"] for mail in emails}
    assert {"booking_received", "receipt", "booking_confirmed"} <= templates
