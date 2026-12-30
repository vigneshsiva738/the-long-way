"""Booking engine: inventory, holds, confirmation, cancellation and refunds.

Concurrency notes
-----------------
Seat inventory is mutated with a single conditional UPDATE
(`seats_taken + n <= capacity`) so two simultaneous checkouts can never
oversell a departure, even without application-level locks. Every state
change is written to the audit log.
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import and_, case, func, select, update
from sqlalchemy.orm import Session

from ..config import settings
from ..errors import AppError, ConflictError, NotFoundError, SoldOutError
from ..models import AuditLog, Booking, Departure, Payment, PromoCode, Trip, User
from ..security import booking_reference
from . import payments
from .notifications import email_service
from .pricing import cancellation_policy, quote, refund_bps_for

log = logging.getLogger("app.bookings")


def utcnow() -> datetime:
    return datetime.now(UTC)


def as_aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=UTC)


# --------------------------------------------------------------------------- #
# Inventory
# --------------------------------------------------------------------------- #
def reserve_seats(db: Session, departure_id: str, travellers: int) -> Departure:
    """Atomically claim seats. Raises SoldOutError if the train has left."""
    result = db.execute(
        update(Departure)
        .where(
            and_(
                Departure.id == departure_id,
                Departure.seats_taken + travellers <= Departure.capacity,
                Departure.status.in_(("scheduled", "guaranteed")),
            )
        )
        .values(seats_taken=Departure.seats_taken + travellers)
    )
    if result.rowcount != 1:
        db.rollback()
        raise SoldOutError("Those seats were just taken. Try a different date.")
    db.flush()

    # Read the committed inventory back (the ORM object may be stale after a
    # core-level UPDATE) and flag the departure as sold out when it fills.
    seats_taken, capacity = db.execute(
        select(Departure.seats_taken, Departure.capacity).where(Departure.id == departure_id)
    ).one()
    if seats_taken >= capacity:
        db.execute(update(Departure).where(Departure.id == departure_id).values(status="sold_out"))
        db.flush()
    departure = db.get(Departure, departure_id)
    db.refresh(departure)
    return departure


def release_seats(db: Session, departure_id: str, travellers: int) -> None:
    db.execute(
        update(Departure)
        .where(Departure.id == departure_id)
        .values(
            seats_taken=case(
                (Departure.seats_taken - travellers < 0, 0),
                else_=Departure.seats_taken - travellers,
            )
        )
    )
    db.execute(
        update(Departure)
        .where(
            and_(
                Departure.id == departure_id,
                Departure.status == "sold_out",
                Departure.seats_taken < Departure.capacity,
            )
        )
        .values(status="scheduled")
    )
    db.flush()


# --------------------------------------------------------------------------- #
# Promo redemption
# --------------------------------------------------------------------------- #
def redeem_promo(db: Session, code: str) -> None:
    result = db.execute(
        update(PromoCode)
        .where(
            and_(
                PromoCode.code == code, (PromoCode.max_uses.is_(None)) | (PromoCode.uses < PromoCode.max_uses)
            )
        )
        .values(uses=PromoCode.uses + 1)
    )
    if result.rowcount != 1:
        db.rollback()
        raise ConflictError("That promo code has just been fully redeemed.")


# --------------------------------------------------------------------------- #
# Create
# --------------------------------------------------------------------------- #
def create_booking(
    db: Session,
    *,
    user: User,
    trip_id: str,
    departure_id: str,
    travellers: int,
    contact_name: str,
    contact_email: str,
    contact_phone: str | None,
    promo_code: str | None,
    notes: str | None,
    payment_option: str = "full",
    idempotency_key: str | None = None,
    request_id: str | None = None,
) -> tuple[Booking, Payment, str]:
    # 1. Idempotent replay ---------------------------------------------------
    if idempotency_key:
        existing = db.execute(
            select(Booking).where(Booking.idempotency_key == idempotency_key)
        ).scalar_one_or_none()
        if existing:
            payment = db.execute(select(Payment).where(Payment.booking_id == existing.id)).scalars().first()
            return existing, payment, "payment"

    # 2. Validate references -------------------------------------------------
    trip = db.get(Trip, trip_id)
    if trip is None or not trip.is_published:
        raise NotFoundError("That journey isn’t available.")
    departure = db.get(Departure, departure_id)
    if departure is None or departure.trip_id != trip.id:
        raise NotFoundError("That departure doesn’t exist for this journey.")
    if departure.status == "cancelled":
        raise ConflictError("This departure has been cancelled. Please pick another date.")
    if departure.start_date <= date.today():
        raise ConflictError("That departure has already left. Please pick a future date.")

    breakdown = quote(db, trip, departure, travellers, promo_code)

    # 3. Claim inventory (atomic) -------------------------------------------
    reserve_seats(db, departure.id, travellers)
    if breakdown["promo_code"]:
        redeem_promo(db, breakdown["promo_code"])

    # 4. Persist booking ----------------------------------------------------
    amount = breakdown["total_cents"] if payment_option == "full" else breakdown["deposit_cents"]
    booking = Booking(
        reference=booking_reference(),
        user_id=user.id,
        trip_id=trip.id,
        departure_id=departure.id,
        travellers=travellers,
        contact_name=contact_name.strip(),
        contact_email=str(contact_email).lower().strip(),
        contact_phone=contact_phone,
        notes=notes,
        promo_code=breakdown["promo_code"],
        subtotal_cents=breakdown["subtotal_cents"],
        discount_cents=breakdown["discount_cents"],
        tax_cents=breakdown["tax_cents"],
        total_cents=breakdown["total_cents"],
        currency=breakdown["currency"],
        status="pending",
        payment_status="unpaid",
        hold_expires_at=utcnow() + timedelta(minutes=settings.booking_hold_minutes),
        idempotency_key=idempotency_key,
        policy_snapshot=cancellation_policy(),
    )
    db.add(booking)
    db.flush()

    intent = payments.provider.create_intent(
        booking_reference=booking.reference, amount_cents=amount, currency=breakdown["currency"]
    )
    payment = Payment(
        booking_id=booking.id,
        provider=payments.provider.name,
        provider_ref=intent.provider_ref,
        client_secret=intent.client_secret,
        amount_cents=amount,
        currency=breakdown["currency"],
        status="requires_payment",
    )
    db.add(payment)
    db.flush()

    _audit(
        db,
        user.id,
        "booking.created",
        "booking",
        booking.id,
        {
            "total_cents": booking.total_cents,
            "travellers": travellers,
            "departure_id": departure.id,
            "payment_option": payment_option,
        },
        request_id,
    )

    db.refresh(booking)
    email_service.booking_received(booking)
    log.info("booking_created", extra={"reference": booking.reference, "amount": amount})
    return booking, payment, "payment"


# --------------------------------------------------------------------------- #
# Confirm
# --------------------------------------------------------------------------- #
def mark_paid(
    db: Session,
    booking: Booking,
    payment: Payment,
    *,
    method: str | None = None,
    provider_ref: str | None = None,
    request_id: str | None = None,
) -> Booking:
    if booking.status in {"cancelled", "expired"}:
        raise ConflictError(f"This booking is {booking.status} and cannot be paid.")

    payment.status = "succeeded"
    payment.method = method or payment.method or "card"
    if provider_ref:
        payment.provider_ref = provider_ref
    db.flush()  # the aggregate below must see this success

    paid_total = db.execute(
        select(func.coalesce(func.sum(Payment.amount_cents), 0)).where(
            and_(Payment.booking_id == booking.id, Payment.status == "succeeded")
        )
    ).scalar_one()
    booking.payment_status = "paid" if paid_total >= booking.total_cents else "requires_action"
    if booking.status == "pending":
        booking.status = "confirmed"
        booking.confirmed_at = utcnow()
    booking.hold_expires_at = None

    _audit(
        db,
        None,
        "booking.paid",
        "booking",
        booking.id,
        {"amount_cents": payment.amount_cents, "provider_ref": payment.provider_ref},
        request_id,
    )
    db.flush()
    db.refresh(booking)
    email_service.payment_receipt(booking, payment.amount_cents)
    email_service.booking_confirmed(booking)
    return booking


def confirm_payment(
    db: Session,
    *,
    payment: Payment,
    method: str,
    simulate: str = "success",
    request_id: str | None = None,
) -> tuple[Payment, Booking]:
    booking = db.get(Booking, payment.booking_id)
    if booking is None:
        raise NotFoundError("Booking not found.")
    if payment.status in {"succeeded", "refunded"}:
        return payment, booking

    if simulate == "decline":
        payment.status = "failed"
        payment.failure_reason = "card_declined"
        payment.method = method
        booking.payment_status = "failed"
        _audit(db, None, "payment.failed", "payment", payment.id, {"reason": "card_declined"}, request_id)
        db.flush()
        raise payments_problem()

    payments.provider.confirm_intent(payment.provider_ref or "sbx", method=method)
    mark_paid(db, booking, payment, method=method, request_id=request_id)
    return payment, booking


def payments_problem() -> AppError:
    from ..errors import PaymentError

    return PaymentError("The card was declined. Try another method or contact us.")


# --------------------------------------------------------------------------- #
# Cancel / refund
# --------------------------------------------------------------------------- #
def _refund_cents(booking: Booking) -> tuple[int, int]:
    """Policy refund for a customer-initiated cancellation."""
    days_before = (booking.departure.start_date - date.today()).days
    bps = refund_bps_for(days_before)
    paid = sum(p.amount_cents for p in booking.payments if p.status in {"succeeded", "partially_refunded"})
    already = sum(p.refunded_cents for p in booking.payments)
    target = min(paid, booking.total_cents) * bps // 10000
    return max(0, target - already), bps


def cancel_booking(
    db: Session,
    booking: Booking,
    *,
    reason: str | None = None,
    actor_id: str | None = None,
    request_id: str | None = None,
) -> Booking:
    if booking.status in {"cancelled", "expired"}:
        raise ConflictError(f"This booking is already {booking.status}.")

    refund_due, bps = _refund_cents(booking)
    for payment in booking.payments:
        if payment.status in {"succeeded", "partially_refunded"} and refund_due > 0:
            share = min(refund_due, payment.amount_cents - payment.refunded_cents)
            if share <= 0:
                continue
            payments.provider.refund(payment.provider_ref or "sbx", share)
            payment.refunded_cents += share
            payment.status = (
                "refunded" if payment.refunded_cents >= payment.amount_cents else "partially_refunded"
            )
            refund_due -= share

    total_refunded = booking.refund_cents + sum(p.refunded_cents for p in booking.payments)
    release_seats(db, booking.departure_id, booking.travellers)
    booking.status = "cancelled"
    booking.cancelled_at = utcnow()
    booking.cancellation_reason = reason
    booking.hold_expires_at = None
    booking.refund_cents = total_refunded
    paid = sum(
        p.amount_cents
        for p in booking.payments
        if p.status in {"succeeded", "partially_refunded", "refunded"}
    )
    if total_refunded > 0:
        booking.payment_status = "refunded" if total_refunded >= paid else "partially_refunded"

    _audit(
        db,
        actor_id,
        "booking.cancelled",
        "booking",
        booking.id,
        {"refund_cents": total_refunded, "refund_bps": bps, "reason": reason},
        request_id,
    )
    db.flush()
    db.refresh(booking)
    email_service.booking_cancelled(booking)
    log.info("booking_cancelled", extra={"reference": booking.reference, "refund": total_refunded})
    return booking


def refund_booking(
    db: Session,
    booking: Booking,
    *,
    amount_cents: int | None = None,
    reason: str | None = None,
    actor_id: str | None = None,
    request_id: str | None = None,
) -> Booking:
    """Discretionary (goodwill) refund used by support, capped at the amount paid."""
    paid = sum(p.amount_cents for p in booking.payments if p.status in {"succeeded", "partially_refunded"})
    refundable = max(0, paid - sum(p.refunded_cents for p in booking.payments))
    amount = refundable if amount_cents is None else min(amount_cents, refundable)
    if amount <= 0:
        raise ConflictError("Nothing left to refund on this booking.")

    remaining = amount
    for payment in booking.payments:
        if remaining <= 0:
            break
        if payment.status not in {"succeeded", "partially_refunded"}:
            continue
        share = min(remaining, payment.amount_cents - payment.refunded_cents)
        if share <= 0:
            continue
        payments.provider.refund(payment.provider_ref or "sbx", share)
        payment.refunded_cents += share
        payment.status = (
            "refunded" if payment.refunded_cents >= payment.amount_cents else "partially_refunded"
        )
        remaining -= share

    booking.refund_cents += amount
    booking.payment_status = "refunded" if booking.refund_cents >= paid else "partially_refunded"
    _audit(
        db,
        actor_id,
        "booking.refunded",
        "booking",
        booking.id,
        {"amount_cents": amount, "reason": reason},
        request_id,
    )
    db.flush()
    db.refresh(booking)
    return booking


# --------------------------------------------------------------------------- #
# Housekeeping
# --------------------------------------------------------------------------- #
def expire_stale_holds(db: Session, *, now: datetime | None = None) -> int:
    """Release seats for unpaid bookings past their hold window."""
    now = now or utcnow()
    stale = (
        db.execute(
            select(Booking).where(and_(Booking.status == "pending", Booking.hold_expires_at.is_not(None)))
        )
        .scalars()
        .all()
    )
    expired = 0
    for booking in stale:
        if as_aware(booking.hold_expires_at) and as_aware(booking.hold_expires_at) < now:
            release_seats(db, booking.departure_id, booking.travellers)
            booking.status = "expired"
            booking.cancellation_reason = "hold_expired"
            for payment in booking.payments:
                if payment.status == "requires_payment":
                    payment.status = "failed"
                    payment.failure_reason = "hold_expired"
            _audit(db, None, "booking.expired", "booking", booking.id, {}, None)
            expired += 1
    db.flush()
    return expired


def complete_past_departures(db: Session) -> int:
    """Mark confirmed bookings whose departure has finished as completed."""
    rows = (
        db.execute(
            select(Booking)
            .join(Departure)
            .where(Booking.status == "confirmed", Departure.end_date < date.today())
        )
        .scalars()
        .all()
    )
    for booking in rows:
        booking.status = "completed"
    db.flush()
    return len(rows)


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _audit(
    db: Session,
    actor_id: str | None,
    action: str,
    entity: str,
    entity_id: str | None,
    meta: dict,
    request_id: str | None,
) -> None:
    db.add(
        AuditLog(
            actor_id=actor_id,
            action=action,
            entity=entity,
            entity_id=entity_id,
            meta=meta or {},
            request_id=request_id,
        )
    )
