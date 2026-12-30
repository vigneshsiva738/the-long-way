"""Signed provider webhooks: signature checks, reconciliation, idempotency."""

from __future__ import annotations

import json
import uuid

from app.security import sign_payload
from tests.conftest import API, first_bookable_trip

PAYLOAD_BASE = {"id": "", "type": "", "data": {}}


def _deliver(client, payload: dict, secret: str | None = None, signature: str | None = None):
    body = json.dumps(payload).encode()
    headers = {
        "Content-Type": "application/json",
        "X-Signature": signature if signature is not None else sign_payload(body, secret),
    }
    return client.post(f"{API}/webhooks/payments", content=body, headers=headers)


def _pending_booking(client, customer) -> tuple[dict, dict]:
    trip, departure = first_bookable_trip(client, travellers=1)
    created = client.post(
        f"{API}/bookings",
        headers=customer["headers"],
        json={
            "trip_id": trip["id"],
            "departure_id": departure["id"],
            "travellers": 1,
            "contact_name": "Webhook Tester",
            "contact_email": "webhook@example.com",
        },
    ).json()
    return created["booking"], created["payment"]


def test_invalid_signature_rejected(client):
    response = _deliver(
        client, {**PAYLOAD_BASE, "id": "evt_1", "type": "payment_intent.succeeded"}, signature="deadbeef"
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_signature"


def test_payment_succeeded_confirms_booking(client, customer):
    booking, payment = _pending_booking(client, customer)
    payload = {
        "id": f"evt_{uuid.uuid4().hex[:10]}",
        "type": "payment_intent.succeeded",
        "data": {"payment_ref": payment["provider_ref"], "method": "card"},
    }
    response = _deliver(client, payload)
    assert response.status_code == 202, response.text
    assert response.json()["matched"] is True

    fetched = client.get(f"{API}/bookings/{booking['reference']}", headers=customer["headers"]).json()
    assert fetched["status"] == "confirmed"
    assert fetched["payment_status"] == "paid"


def test_webhook_is_idempotent(client, customer):
    booking, payment = _pending_booking(client, customer)
    payload = {
        "id": f"evt_{uuid.uuid4().hex[:10]}",
        "type": "payment_intent.succeeded",
        "data": {"payment_ref": payment["provider_ref"]},
    }
    first = _deliver(client, payload)
    second = _deliver(client, payload)
    assert first.json().get("duplicate") is not True
    assert second.json()["duplicate"] is True

    fetched = client.get(f"{API}/bookings/{booking['reference']}", headers=customer["headers"]).json()
    assert len([p for p in fetched["payments"] if p["status"] == "succeeded"]) == 1


def test_failed_payment_webhook_marks_booking(client, customer):
    booking, payment = _pending_booking(client, customer)
    payload = {
        "id": f"evt_{uuid.uuid4().hex[:10]}",
        "type": "payment_intent.payment_failed",
        "data": {"payment_ref": payment["provider_ref"], "failure_reason": "insufficient_funds"},
    }
    assert _deliver(client, payload).status_code == 202
    fetched = client.get(f"{API}/bookings/{booking['reference']}", headers=customer["headers"]).json()
    assert fetched["payment_status"] == "failed"


def test_unknown_payment_ref_is_acknowledged(client):
    payload = {
        "id": f"evt_{uuid.uuid4().hex[:10]}",
        "type": "payment_intent.succeeded",
        "data": {"payment_ref": "sbx_pi_does_not_exist"},
    }
    response = _deliver(client, payload)
    assert response.status_code == 202
    assert response.json()["matched"] is False


def test_malformed_payload_rejected(client):
    response = _deliver(client, {"type": "payment_intent.succeeded"})
    assert response.status_code == 400
