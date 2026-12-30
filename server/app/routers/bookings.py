"""Customer booking endpoints: create, list, inspect, pay, cancel."""

from __future__ import annotations

from fastapi import APIRouter, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from ..config import settings
from ..deps import CurrentUser, DbSession, IdempotencyKey, Paging
from ..errors import ConflictError, ForbiddenError, NotFoundError, PaymentError
from ..models import Booking, Payment
from ..ratelimit import limiter
from ..schemas import (
    BookingCreated,
    BookingOut,
    CancelBookingRequest,
    CreateBookingRequest,
    DepartureOut,
    PaymentConfirmRequest,
    PaymentOut,
    TripSummary,
)
from ..services import booking_service, catalog
from ..services.notifications import email_service

router = APIRouter(prefix="/bookings", tags=["bookings"])


def serialize(booking: Booking) -> BookingOut:
    return BookingOut(
        id=booking.id,
        reference=booking.reference,
        status=booking.status,
        payment_status=booking.payment_status,
        travellers=booking.travellers,
        contact_name=booking.contact_name,
        contact_email=booking.contact_email,
        contact_phone=booking.contact_phone,
        subtotal_cents=booking.subtotal_cents,
        discount_cents=booking.discount_cents,
        tax_cents=booking.tax_cents,
        total_cents=booking.total_cents,
        refund_cents=booking.refund_cents,
        currency=booking.currency,
        promo_code=booking.promo_code,
        hold_expires_at=booking.hold_expires_at,
        confirmed_at=booking.confirmed_at,
        cancelled_at=booking.cancelled_at,
        cancellation_reason=booking.cancellation_reason,
        created_at=booking.created_at,
        trip=TripSummary(**catalog.to_summary(booking.trip).model_dump()) if booking.trip else None,
        departure=DepartureOut.model_validate(booking.departure) if booking.departure else None,
        payments=[PaymentOut.model_validate(p) for p in booking.payments],
    )


def _owned(db, reference: str, user) -> Booking:
    booking = db.execute(
        select(Booking)
        .options(selectinload(Booking.payments), selectinload(Booking.trip), selectinload(Booking.departure))
        .where(Booking.reference == reference.strip().upper())
    ).scalar_one_or_none()
    if booking is None:
        raise NotFoundError("Booking not found.")
    if booking.user_id != user.id and not user.is_admin:
        raise ForbiddenError("That booking belongs to another account.")
    return booking


@router.post(
    "",
    response_model=BookingCreated,
    status_code=status.HTTP_201_CREATED,
    summary="Create a booking and hold the seats",
)
@limiter.limit(settings.rate_limit_write)
def create_booking(
    request: Request,
    response: Response,
    payload: CreateBookingRequest,
    user: CurrentUser,
    db: DbSession,
    idempotency_key: IdempotencyKey = None,
):
    booking_service.expire_stale_holds(db)
    booking, payment, next_action = booking_service.create_booking(
        db,
        user=user,
        trip_id=payload.trip_id,
        departure_id=payload.departure_id,
        travellers=payload.travellers,
        contact_name=payload.contact_name,
        contact_email=str(payload.contact_email),
        contact_phone=payload.contact_phone,
        promo_code=payload.promo_code,
        notes=payload.notes,
        payment_option=payload.payment_option,
        idempotency_key=idempotency_key,
        request_id=getattr(request.state, "request_id", None),
    )
    # Commit before responding: the client confirms payment immediately after,
    # and a follow-up read must never race an uncommitted transaction.
    db.commit()
    db.refresh(booking)
    return BookingCreated(
        booking=serialize(booking),
        payment=PaymentOut.model_validate(payment),
        next_action=next_action,
    )


@router.get("", response_model=list[BookingOut], summary="My bookings")
def my_bookings(user: CurrentUser, db: DbSession, paging: Paging):
    booking_service.expire_stale_holds(db)
    rows = (
        db.execute(
            select(Booking)
            .options(
                selectinload(Booking.payments), selectinload(Booking.trip), selectinload(Booking.departure)
            )
            .where(Booking.user_id == user.id)
            .order_by(Booking.created_at.desc())
            .limit(paging.per_page)
            .offset(paging.offset)
        )
        .scalars()
        .all()
    )
    return [serialize(b) for b in rows]


@router.get("/{reference}", response_model=BookingOut, summary="Booking by reference")
def get_booking(reference: str, user: CurrentUser, db: DbSession):
    booking = _owned(db, reference, user)
    return serialize(booking)


@router.post(
    "/{reference}/payments/{payment_id}/confirm",
    response_model=BookingCreated,
    summary="Confirm a payment (sandbox checkout)",
)
@limiter.limit(settings.rate_limit_write)
def confirm_payment(
    request: Request,
    response: Response,
    reference: str,
    payment_id: str,
    payload: PaymentConfirmRequest,
    user: CurrentUser,
    db: DbSession,
):
    booking = _owned(db, reference, user)
    payment = db.get(Payment, payment_id)
    if payment is None or payment.booking_id != booking.id:
        raise NotFoundError("Payment not found on this booking.")
    if booking.status == "cancelled":
        raise ConflictError("This booking was cancelled. Start a new one.")

    try:
        payment, booking = booking_service.confirm_payment(
            db,
            payment=payment,
            method=payload.payment_method,
            simulate=payload.simulate,
            request_id=getattr(request.state, "request_id", None),
        )
    except PaymentError:
        # Persist the failed-payment state before surfacing the error.
        db.commit()
        raise
    db.commit()
    db.refresh(booking)
    return BookingCreated(
        booking=serialize(booking),
        payment=PaymentOut.model_validate(payment),
        next_action="confirmed",
    )


@router.post("/{reference}/cancel", response_model=BookingOut, summary="Cancel and refund by policy")
@limiter.limit(settings.rate_limit_write)
def cancel_booking(
    request: Request,
    response: Response,
    reference: str,
    payload: CancelBookingRequest,
    user: CurrentUser,
    db: DbSession,
):
    booking = _owned(db, reference, user)
    booking = booking_service.cancel_booking(
        db,
        booking,
        reason=payload.reason,
        actor_id=user.id,
        request_id=getattr(request.state, "request_id", None),
    )
    db.commit()
    return serialize(booking)


@router.get("/{reference}/receipt", summary="Receipt payload for the booking")
def receipt(reference: str, user: CurrentUser, db: DbSession):
    booking = _owned(db, reference, user)
    paid = sum(
        p.amount_cents
        for p in booking.payments
        if p.status in {"succeeded", "partially_refunded", "refunded"}
    )
    return {
        "reference": booking.reference,
        "issued_at": booking.created_at,
        "customer": {"name": booking.contact_name, "email": booking.contact_email},
        "journey": {
            "title": booking.trip.title,
            "departure": booking.departure.start_date,
            "returns": booking.departure.end_date,
            "travellers": booking.travellers,
        },
        "lines": [
            {
                "description": f"{booking.trip.title} — {booking.travellers} traveller(s)",
                "amount_cents": booking.subtotal_cents,
            },
            *(
                [{"description": f"Promo {booking.promo_code}", "amount_cents": -booking.discount_cents}]
                if booking.discount_cents
                else []
            ),
            {"description": f"Tax ({settings.tax_rate_bps / 100:g}%)", "amount_cents": booking.tax_cents},
        ],
        "total_cents": booking.total_cents,
        "paid_cents": paid,
        "refunded_cents": booking.refund_cents,
        "currency": booking.currency,
        "status": booking.status,
        "payment_status": booking.payment_status,
    }


@router.get("/{reference}/emails", summary="Notification log for this booking (dev aid)")
def booking_emails(reference: str, user: CurrentUser, db: DbSession):
    booking = _owned(db, reference, user)
    return [
        {"template": m.template, "subject": m.subject, "sent_at": m.sent_at}
        for m in email_service.outbox
        if booking.contact_email in m.to
    ]
