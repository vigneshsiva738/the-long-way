"""Provider → API webhooks.

Signed with HMAC-SHA256 over the raw request body (header `X-Signature`).
Every delivery is recorded in `webhook_events` with a unique (provider,event_id)
constraint, so retries from the provider are processed exactly once.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime

from fastapi import APIRouter, Header, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ..deps import DbSession
from ..errors import AuthError
from ..models import Payment, WebhookEvent
from ..security import verify_signature
from ..services import booking_service

log = logging.getLogger("app.webhooks")
router = APIRouter(prefix="/webhooks", tags=["webhooks"])


@router.post(
    "/payments",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Payment provider callback (HMAC signed, idempotent)",
)
async def payment_webhook(
    request: Request,
    db: DbSession,
    x_signature: str = Header(default="", alias="X-Signature"),
):
    raw = await request.body()
    if not verify_signature(raw, x_signature):
        raise AuthError("Invalid webhook signature.", code="invalid_signature")

    try:
        payload = json.loads(raw or b"{}")
    except json.JSONDecodeError:
        raise AuthError("Malformed webhook body.", code="invalid_payload", status_code=400) from None

    event_id = str(payload.get("id") or "")
    event_type = str(payload.get("type") or "")
    if not event_id or not event_type:
        raise AuthError("Webhook is missing id or type.", code="invalid_payload", status_code=400)

    event = WebhookEvent(provider="sandbox", event_id=event_id, event_type=event_type, payload=payload)
    db.add(event)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        log.info("webhook_duplicate", extra={"event_id": event_id, "type": event_type})
        return {"received": True, "duplicate": True}

    data = payload.get("data") or {}
    payment_ref = data.get("payment_ref") or data.get("provider_ref")
    payment = None
    if payment_ref:
        payment = db.execute(select(Payment).where(Payment.provider_ref == payment_ref)).scalar_one_or_none()

    if payment is None:
        # Nothing to reconcile, but acknowledge so the provider stops retrying.
        event.processed_at = datetime.now(UTC)
        db.flush()
        return {"received": True, "matched": False}

    booking = payment.booking

    if event_type in {"payment_intent.succeeded", "charge.succeeded"}:
        if payment.status not in {"succeeded", "refunded"}:
            booking_service.mark_paid(
                db,
                booking,
                payment,
                method=data.get("method", "card"),
                provider_ref=payment_ref,
                request_id="webhook",
            )
    elif event_type in {"payment_intent.payment_failed", "charge.failed"}:
        payment.status = "failed"
        payment.failure_reason = data.get("failure_reason", "provider_declined")
        booking.payment_status = "failed"
    elif event_type in {"charge.refunded", "refund.succeeded"}:
        amount = int(data.get("amount_cents") or 0)
        if amount > 0:
            payment.refunded_cents = min(payment.amount_cents, payment.refunded_cents + amount)
            payment.status = (
                "refunded" if payment.refunded_cents >= payment.amount_cents else "partially_refunded"
            )
            booking.refund_cents = sum(p.refunded_cents for p in booking.payments)
            booking.payment_status = (
                "refunded" if booking.refund_cents >= booking.total_cents else "partially_refunded"
            )

    event.processed_at = datetime.now(UTC)
    db.commit()
    log.info("webhook_processed", extra={"type": event_type, "event_id": event_id})
    return {"received": True, "matched": True, "booking_status": booking.status}
