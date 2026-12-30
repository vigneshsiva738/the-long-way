"""Domain model.

Money is always stored as integer minor units (cents) to avoid float drift.
All timestamps are timezone-aware UTC.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


def new_id() -> str:
    return uuid.uuid4().hex


def utcnow() -> datetime:
    return datetime.now(UTC)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


# --------------------------------------------------------------------------- #
# Identity
# --------------------------------------------------------------------------- #
class User(TimestampMixin, Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(40))
    role: Mapped[str] = mapped_column(String(20), default="customer", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    marketing_opt_in: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    bookings: Mapped[list[Booking]] = relationship(back_populates="user")
    reviews: Mapped[list[Review]] = relationship(back_populates="user")

    __table_args__ = (CheckConstraint("role IN ('customer','admin','support')", name="ck_user_role"),)

    @property
    def is_admin(self) -> bool:
        return self.role in {"admin", "support"}


class RefreshToken(Base):
    """Rotating refresh tokens. Only a SHA-256 hash is persisted."""

    __tablename__ = "refresh_tokens"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    user_agent: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    user: Mapped[User] = relationship()


# --------------------------------------------------------------------------- #
# Catalogue
# --------------------------------------------------------------------------- #
class Trip(TimestampMixin, Base):
    __tablename__ = "trips"

    id: Mapped[str] = mapped_column(String(48), primary_key=True)  # slug id
    slug: Mapped[str] = mapped_column(String(80), unique=True, index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    destination: Mapped[str] = mapped_column(String(160), nullable=False)
    country: Mapped[str] = mapped_column(String(80), nullable=False)
    category: Mapped[str] = mapped_column(String(40), index=True, nullable=False)
    pace: Mapped[str] = mapped_column(String(20), default="active", nullable=False)
    seasons: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    hero_image: Mapped[str] = mapped_column(String(255), nullable=False)
    highlights: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    includes: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    excludes: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    itinerary: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    duration_days: Mapped[int] = mapped_column(Integer, nullable=False)
    max_group_size: Mapped[int] = mapped_column(Integer, default=12, nullable=False)
    base_price_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    rating_avg: Mapped[float] = mapped_column(default=0.0, nullable=False)
    rating_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_published: Mapped[bool] = mapped_column(Boolean, default=True, index=True, nullable=False)
    sort_weight: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    departures: Mapped[list[Departure]] = relationship(
        back_populates="trip", cascade="all, delete-orphan", order_by="Departure.start_date"
    )
    reviews: Mapped[list[Review]] = relationship(back_populates="trip", cascade="all, delete-orphan")

    __table_args__ = (
        CheckConstraint("base_price_cents >= 0", name="ck_trip_price"),
        CheckConstraint("duration_days > 0", name="ck_trip_duration"),
        Index("ix_trips_category_published", "category", "is_published"),
    )


class Departure(TimestampMixin, Base):
    """A dated, bookable instance of a trip with its own seat inventory."""

    __tablename__ = "departures"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    trip_id: Mapped[str] = mapped_column(
        ForeignKey("trips.id", ondelete="CASCADE"), index=True, nullable=False
    )
    start_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    price_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    capacity: Mapped[int] = mapped_column(Integer, nullable=False)
    seats_taken: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="scheduled", nullable=False)

    trip: Mapped[Trip] = relationship(back_populates="departures")
    bookings: Mapped[list[Booking]] = relationship(back_populates="departure")

    __table_args__ = (
        UniqueConstraint("trip_id", "start_date", name="uq_departure_trip_date"),
        CheckConstraint("seats_taken >= 0", name="ck_dep_seats_nonneg"),
        CheckConstraint("capacity > 0", name="ck_dep_capacity"),
        CheckConstraint("status IN ('scheduled','guaranteed','sold_out','cancelled')", name="ck_dep_status"),
    )

    @property
    def seats_left(self) -> int:
        return max(0, self.capacity - self.seats_taken)

    @property
    def is_bookable(self) -> bool:
        return self.status in {"scheduled", "guaranteed"} and self.seats_left > 0


# --------------------------------------------------------------------------- #
# Commerce
# --------------------------------------------------------------------------- #
class PromoCode(TimestampMixin, Base):
    __tablename__ = "promo_codes"

    code: Mapped[str] = mapped_column(String(40), primary_key=True)
    kind: Mapped[str] = mapped_column(String(10), nullable=False)  # percent | fixed
    value: Mapped[int] = mapped_column(Integer, nullable=False)  # bps or cents
    min_subtotal_cents: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_uses: Mapped[int | None] = mapped_column(Integer)
    uses: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    valid_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    valid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    trip_ids: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    __table_args__ = (CheckConstraint("kind IN ('percent','fixed')", name="ck_promo_kind"),)


class Booking(TimestampMixin, Base):
    __tablename__ = "bookings"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    reference: Mapped[str] = mapped_column(String(20), unique=True, index=True, nullable=False)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    trip_id: Mapped[str] = mapped_column(
        ForeignKey("trips.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    departure_id: Mapped[str] = mapped_column(
        ForeignKey("departures.id", ondelete="RESTRICT"), index=True, nullable=False
    )

    travellers: Mapped[int] = mapped_column(Integer, nullable=False)
    contact_name: Mapped[str] = mapped_column(String(120), nullable=False)
    contact_email: Mapped[str] = mapped_column(String(255), nullable=False)
    contact_phone: Mapped[str | None] = mapped_column(String(40))
    notes: Mapped[str | None] = mapped_column(Text)

    promo_code: Mapped[str | None] = mapped_column(String(40))
    subtotal_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    discount_cents: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    tax_cents: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="USD", nullable=False)
    refund_cents: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    status: Mapped[str] = mapped_column(String(20), default="pending", index=True, nullable=False)
    payment_status: Mapped[str] = mapped_column(String(20), default="unpaid", nullable=False)
    hold_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancellation_reason: Mapped[str | None] = mapped_column(String(255))
    idempotency_key: Mapped[str | None] = mapped_column(String(80), unique=True)
    policy_snapshot: Mapped[list] = mapped_column(JSON, default=list, nullable=False)

    user: Mapped[User] = relationship(back_populates="bookings")
    trip: Mapped[Trip] = relationship()
    departure: Mapped[Departure] = relationship(back_populates="bookings")
    payments: Mapped[list[Payment]] = relationship(
        back_populates="booking", cascade="all, delete-orphan", order_by="Payment.created_at"
    )

    __table_args__ = (
        CheckConstraint("travellers > 0", name="ck_booking_travellers"),
        CheckConstraint(
            "status IN ('pending','confirmed','cancelled','completed','expired')",
            name="ck_booking_status",
        ),
        CheckConstraint(
            "payment_status IN ('unpaid','requires_action','paid','partially_refunded','refunded','failed')",
            name="ck_booking_payment_status",
        ),
        Index("ix_bookings_status_created", "status", "created_at"),
    )


class Payment(Base):
    __tablename__ = "payments"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    booking_id: Mapped[str] = mapped_column(
        ForeignKey("bookings.id", ondelete="CASCADE"), index=True, nullable=False
    )
    provider: Mapped[str] = mapped_column(String(30), default="sandbox", nullable=False)
    provider_ref: Mapped[str | None] = mapped_column(String(120), index=True)
    client_secret: Mapped[str | None] = mapped_column(String(120))
    amount_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    refunded_cents: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="USD", nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="requires_payment", nullable=False)
    method: Mapped[str | None] = mapped_column(String(40))
    failure_reason: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    booking: Mapped[Booking] = relationship(back_populates="payments")

    __table_args__ = (
        CheckConstraint(
            "status IN ('requires_payment','requires_action','succeeded','failed','refunded','partially_refunded')",
            name="ck_payment_status",
        ),
    )


class WebhookEvent(Base):
    """Idempotency ledger for provider callbacks."""

    __tablename__ = "webhook_events"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    provider: Mapped[str] = mapped_column(String(30), nullable=False)
    event_id: Mapped[str] = mapped_column(String(120), nullable=False)
    event_type: Mapped[str] = mapped_column(String(80), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (UniqueConstraint("provider", "event_id", name="uq_webhook_provider_event"),)


# --------------------------------------------------------------------------- #
# Engagement / ops
# --------------------------------------------------------------------------- #
class Review(TimestampMixin, Base):
    __tablename__ = "reviews"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    trip_id: Mapped[str] = mapped_column(
        ForeignKey("trips.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    booking_id: Mapped[str] = mapped_column(
        ForeignKey("bookings.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    rating: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(140), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True, nullable=False)
    verified: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    trip: Mapped[Trip] = relationship(back_populates="reviews")
    user: Mapped[User] = relationship(back_populates="reviews")

    __table_args__ = (
        CheckConstraint("rating BETWEEN 1 AND 5", name="ck_review_rating"),
        CheckConstraint("status IN ('pending','published','rejected')", name="ck_review_status"),
    )


class NewsletterSubscriber(Base):
    __tablename__ = "newsletter_subscribers"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    source: Mapped[str] = mapped_column(String(60), default="site")
    confirmed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    unsubscribed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    actor_id: Mapped[str | None] = mapped_column(String(32), index=True)
    action: Mapped[str] = mapped_column(String(80), index=True, nullable=False)
    entity: Mapped[str] = mapped_column(String(60), nullable=False)
    entity_id: Mapped[str | None] = mapped_column(String(64), index=True)
    meta: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    request_id: Mapped[str | None] = mapped_column(String(36))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
