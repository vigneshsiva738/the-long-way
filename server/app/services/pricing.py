"""Pricing, promo validation and cancellation policy maths.

All money is integer cents. Tax is applied after discounts (EU-style tax
inclusive display is out of scope; the API is explicit about the breakdown).
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..errors import AppError
from ..models import Departure, PromoCode, Trip


class PromoInvalid(AppError):
    status_code = 422
    code = "promo_invalid"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def cancellation_policy() -> list[dict]:
    labels = {10000: "Full refund", 5000: "50% refund", 0: "Non-refundable"}
    return [
        {
            "days_before_departure": days,
            "refund_bps": bps,
            "refund_percent": bps / 100,
            "label": labels.get(bps, f"{bps / 100:g}% refund"),
        }
        for days, bps in settings.refund_tiers
    ]


def refund_bps_for(days_before_departure: int, tiers: list | None = None) -> int:
    """Highest tier whose threshold the booking still meets."""
    table = tiers or [p["refund_bps"] if isinstance(p, dict) else p for p in settings.refund_tiers]
    thresholds = [t for t in settings.refund_tiers]
    for days, bps in thresholds:
        if days_before_departure >= days:
            return bps
    return 0


def resolve_promo(db: Session, code: str | None, trip_id: str, subtotal_cents: int) -> tuple[PromoCode | None, int]:
    """Return (promo, discount_cents). Raises PromoInvalid when unusable."""
    if not code:
        return None, 0
    promo = db.execute(select(PromoCode).where(PromoCode.code == code.strip().upper())).scalar_one_or_none()
    if promo is None or not promo.is_active:
        raise PromoInvalid("That promo code isn’t valid.")
    now = _now()
    if _aware(promo.valid_from) and now < _aware(promo.valid_from):
        raise PromoInvalid("That promo code isn’t active yet.")
    if _aware(promo.valid_until) and now > _aware(promo.valid_until):
        raise PromoInvalid("That promo code has expired.")
    if promo.max_uses is not None and promo.uses >= promo.max_uses:
        raise PromoInvalid("That promo code has been fully redeemed.")
    if promo.trip_ids and trip_id not in promo.trip_ids:
        raise PromoInvalid("That promo code doesn’t apply to this journey.")
    if subtotal_cents < promo.min_subtotal_cents:
        raise PromoInvalid(
            f"Spend at least ${promo.min_subtotal_cents / 100:,.0f} to use this code."
        )
    if promo.kind == "percent":
        discount = subtotal_cents * promo.value // 10000
    else:
        discount = min(promo.value, subtotal_cents)
    return promo, discount


def promo_label(promo: PromoCode) -> str:
    return f"{promo.value / 100:g}% off" if promo.kind == "percent" else f"${promo.value / 100:,.0f} off"


def quote(
    db: Session,
    trip: Trip,
    departure: Departure,
    travellers: int,
    promo_code: str | None = None,
) -> dict:
    unit = departure.price_cents
    subtotal = unit * travellers
    promo, discount = resolve_promo(db, promo_code, trip.id, subtotal)
    taxable = max(0, subtotal - discount)
    tax = round(taxable * settings.tax_rate_bps / 10000)
    total = taxable + tax
    deposit = round(total * settings.deposit_rate_bps / 10000)
    return {
        "currency": settings.currency,
        "unit_price_cents": unit,
        "travellers": travellers,
        "subtotal_cents": subtotal,
        "discount_cents": discount,
        "tax_rate_bps": settings.tax_rate_bps,
        "tax_cents": tax,
        "total_cents": total,
        "deposit_cents": deposit,
        "promo_code": promo.code if promo else None,
        "promo_label": promo_label(promo) if promo else None,
        "seats_left": departure.seats_left,
        "cancellation_policy": cancellation_policy(),
    }
