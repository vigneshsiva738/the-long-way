"""Transactional email adapter.

The default driver logs messages and keeps them in an in-process outbox so
tests and local demos can assert on what a customer would receive. Swap the
driver for SES/Postmark/Resend in production without touching call sites.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime

from ..models import Booking

log = logging.getLogger("app.notifications")


@dataclass
class OutboundEmail:
    to: str
    subject: str
    body: str
    template: str
    sent_at: datetime = field(default_factory=lambda: datetime.now(UTC))


class EmailService:
    def __init__(self) -> None:
        self.outbox: list[OutboundEmail] = []

    # -- driver -----------------------------------------------------------
    def send(self, to: str, subject: str, body: str, template: str) -> OutboundEmail:
        message = OutboundEmail(to=to, subject=subject, body=body, template=template)
        self.outbox.append(message)
        if len(self.outbox) > 500:
            self.outbox = self.outbox[-500:]
        log.info("email_sent", extra={"template": template, "to": to, "subject": subject})
        return message

    # -- templates --------------------------------------------------------
    def booking_confirmed(self, booking: Booking) -> OutboundEmail:
        trip = booking.trip
        dep = booking.departure
        body = (
            f"Hi {booking.contact_name.split(' ')[0]},\n\n"
            f"You're going to {trip.destination}. Here are the details:\n\n"
            f"  Reference : {booking.reference}\n"
            f"  Journey   : {trip.title}\n"
            f"  Departs   : {dep.start_date:%d %B %Y}\n"
            f"  Returns   : {dep.end_date:%d %B %Y}\n"
            f"  Travellers: {booking.travellers}\n"
            f"  Total     : ${booking.total_cents / 100:,.2f} {booking.currency}\n\n"
            f"Free cancellation up to 60 days before departure. Reply to this email "
            f"any time - a real person answers.\n\n"
            f"- The Long Way"
        )
        return self.send(
            booking.contact_email,
            f"You're booked: {trip.title} ({booking.reference})",
            body,
            "booking_confirmed",
        )

    def booking_received(self, booking: Booking) -> OutboundEmail:
        body = (
            f"Hi {booking.contact_name.split(' ')[0]},\n\n"
            f"We're holding {booking.travellers} seat(s) on {booking.trip.title} for "
            f"{settings_hold_minutes()} minutes.\n"
            f"Reference: {booking.reference}\n"
            f"Amount due: ${booking.total_cents / 100:,.2f} {booking.currency}\n\n"
            f"Complete payment to confirm your place."
        )
        return self.send(
            booking.contact_email, f"Your seats are on hold ({booking.reference})", body, "booking_received"
        )

    def booking_cancelled(self, booking: Booking) -> OutboundEmail:
        body = (
            f"Hi {booking.contact_name.split(' ')[0]},\n\n"
            f"Booking {booking.reference} is cancelled.\n"
            f"Refund issued: ${booking.refund_cents / 100:,.2f} {booking.currency}\n\n"
            f"If anything about this looks wrong, just reply.\n\n- The Long Way"
        )
        return self.send(
            booking.contact_email, f"Booking cancelled ({booking.reference})", body, "booking_cancelled"
        )

    def payment_receipt(self, booking: Booking, amount_cents: int) -> OutboundEmail:
        body = (
            f"Receipt for {booking.reference}\n\n"
            f"We received ${amount_cents / 100:,.2f} {booking.currency} for {booking.trip.title}.\n"
            f"Departure: {booking.departure.start_date:%d %B %Y}."
        )
        return self.send(booking.contact_email, f"Receipt · {booking.reference}", body, "receipt")

    def welcome(self, email: str, name: str) -> OutboundEmail:
        body = (
            f"Hi {name.split(' ')[0]},\n\nWelcome to The Long Way. Field Notes lands "
            f"once a month: new departures, guide stories, and the occasional "
            f"trail report. No noise in between.\n\n- The Long Way"
        )
        return self.send(email, "You're on the list", body, "welcome")


def settings_hold_minutes() -> int:
    from ..config import settings

    return settings.booking_hold_minutes


email_service = EmailService()
