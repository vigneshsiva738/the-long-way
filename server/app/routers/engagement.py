"""Newsletter capture and lightweight site settings."""
from __future__ import annotations

from fastapi import APIRouter, Request, Response, status
from sqlalchemy import select

from ..config import settings
from ..deps import DbSession
from ..models import NewsletterSubscriber
from ..ratelimit import limiter
from ..schemas import NewsletterRequest

router = APIRouter(tags=["engagement"])


@router.post("/newsletter", status_code=status.HTTP_202_ACCEPTED,
             summary="Subscribe to Field Notes (idempotent)")
@limiter.limit(settings.rate_limit_write)
def subscribe(request: Request, response: Response, payload: NewsletterRequest, db: DbSession):
    email = str(payload.email).lower().strip()
    existing = db.execute(
        select(NewsletterSubscriber).where(NewsletterSubscriber.email == email)
    ).scalar_one_or_none()
    if existing:
        if existing.unsubscribed_at is not None:
            existing.unsubscribed_at = None
            existing.confirmed = True
            db.flush()
            return {"status": "resubscribed", "email": email}
        return {"status": "already_subscribed", "email": email}

    db.add(NewsletterSubscriber(email=email, source=payload.source[:60], confirmed=True))
    db.commit()
    return {"status": "subscribed", "email": email}


@router.get("/site", summary="Public site configuration")
def site_config():
    return {
        "brand": "The Long Way",
        "currency": settings.currency,
        "tax_rate_bps": settings.tax_rate_bps,
        "deposit_rate_bps": settings.deposit_rate_bps,
        "booking_hold_minutes": settings.booking_hold_minutes,
        "cancellation_policy": [
            {"days_before_departure": days, "refund_percent": bps / 100}
            for days, bps in settings.refund_tiers
        ],
        "support_email": "hello@thelongway.co",
    }
