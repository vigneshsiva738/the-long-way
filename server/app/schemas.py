"""Pydantic contracts (request/response shapes)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

ORM = ConfigDict(from_attributes=True)


# --------------------------------------------------------------------------- #
# Auth
# --------------------------------------------------------------------------- #
class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=72)
    full_name: str = Field(min_length=2, max_length=120)
    phone: str | None = Field(default=None, max_length=40)
    marketing_opt_in: bool = False


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=72)


class RefreshRequest(BaseModel):
    refresh_token: str


class UserOut(BaseModel):
    model_config = ORM
    id: str
    email: EmailStr
    full_name: str
    phone: str | None = None
    role: str
    marketing_opt_in: bool
    created_at: datetime


class UpdateProfileRequest(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    phone: str | None = Field(default=None, max_length=40)
    marketing_opt_in: bool | None = None


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    user: UserOut


# --------------------------------------------------------------------------- #
# Catalogue
# --------------------------------------------------------------------------- #
class DepartureOut(BaseModel):
    model_config = ORM
    id: str
    start_date: date
    end_date: date
    price_cents: int
    capacity: int
    seats_left: int
    seats_taken: int
    status: str
    is_bookable: bool


class TripSummary(BaseModel):
    model_config = ORM
    id: str
    slug: str
    title: str
    destination: str
    country: str
    category: str
    pace: str
    seasons: list[str]
    summary: str
    hero_image: str
    duration_days: int
    max_group_size: int
    base_price_cents: int
    rating_avg: float
    rating_count: int
    next_departure: date | None = None
    seats_left: int | None = None
    badge: str | None = None


class TripDetail(TripSummary):
    description: str
    highlights: list[str]
    includes: list[str]
    excludes: list[str]
    itinerary: list[dict[str, Any]]
    departures: list[DepartureOut] = []


class TripListResponse(BaseModel):
    items: list[TripSummary]
    total: int
    page: int
    per_page: int
    pages: int
    facets: dict[str, dict[str, int]] = {}


class AvailabilityDay(BaseModel):
    date: date
    available: bool
    seats_left: int
    price_cents: int | None = None
    departure_id: str | None = None


class AvailabilityResponse(BaseModel):
    trip_id: str
    month: str
    days: list[AvailabilityDay]
    departures: list[DepartureOut]


# --------------------------------------------------------------------------- #
# Pricing / booking
# --------------------------------------------------------------------------- #
class QuoteRequest(BaseModel):
    trip_id: str
    departure_id: str
    travellers: int = Field(ge=1, le=24)
    promo_code: str | None = Field(default=None, max_length=40)


class PriceBreakdown(BaseModel):
    currency: str
    unit_price_cents: int
    travellers: int
    subtotal_cents: int
    discount_cents: int
    tax_rate_bps: int
    tax_cents: int
    total_cents: int
    deposit_cents: int
    promo_code: str | None = None
    promo_label: str | None = None
    seats_left: int
    cancellation_policy: list[dict[str, Any]] = []


class CreateBookingRequest(BaseModel):
    trip_id: str
    departure_id: str
    travellers: int = Field(ge=1, le=24)
    contact_name: str = Field(min_length=2, max_length=120)
    contact_email: EmailStr
    contact_phone: str | None = Field(default=None, max_length=40)
    promo_code: str | None = Field(default=None, max_length=40)
    notes: str | None = Field(default=None, max_length=1000)
    payment_option: Literal["full", "deposit"] = "full"
    marketing_opt_in: bool = False

    @field_validator("contact_phone")
    @classmethod
    def _phone(cls, v: str | None) -> str | None:
        if v and len(v.strip()) < 6:
            raise ValueError("Phone number looks too short.")
        return v


class PaymentOut(BaseModel):
    model_config = ORM
    id: str
    status: str
    amount_cents: int
    refunded_cents: int
    currency: str
    provider: str
    provider_ref: str | None = None
    client_secret: str | None = None
    created_at: datetime


class BookingOut(BaseModel):
    model_config = ORM
    id: str
    reference: str
    status: str
    payment_status: str
    travellers: int
    contact_name: str
    contact_email: str
    contact_phone: str | None = None
    subtotal_cents: int
    discount_cents: int
    tax_cents: int
    total_cents: int
    refund_cents: int
    currency: str
    promo_code: str | None = None
    hold_expires_at: datetime | None = None
    confirmed_at: datetime | None = None
    cancelled_at: datetime | None = None
    cancellation_reason: str | None = None
    created_at: datetime
    trip: TripSummary | None = None
    departure: DepartureOut | None = None
    payments: list[PaymentOut] = []


class BookingCreated(BaseModel):
    booking: BookingOut
    payment: PaymentOut
    next_action: str


class CancelBookingRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=255)


class PaymentConfirmRequest(BaseModel):
    payment_method: str = Field(default="card", max_length=40)
    simulate: Literal["success", "decline"] = "success"


# --------------------------------------------------------------------------- #
# Reviews / newsletter
# --------------------------------------------------------------------------- #
class ReviewCreate(BaseModel):
    booking_reference: str
    rating: int = Field(ge=1, le=5)
    title: str = Field(min_length=3, max_length=140)
    body: str = Field(min_length=20, max_length=4000)


class ReviewOut(BaseModel):
    model_config = ORM
    id: str
    rating: int
    title: str
    body: str
    status: str
    verified: bool
    created_at: datetime
    author_name: str | None = None
    trip_title: str | None = None


class NewsletterRequest(BaseModel):
    email: EmailStr
    source: str = Field(default="site", max_length=60)


# --------------------------------------------------------------------------- #
# Admin
# --------------------------------------------------------------------------- #
class TripUpsert(BaseModel):
    title: str = Field(min_length=3, max_length=160)
    destination: str = Field(min_length=2, max_length=160)
    country: str = Field(min_length=2, max_length=80)
    category: str = Field(pattern="^(mountains|desert|coast|culture)$")
    pace: Literal["slow", "active", "wild"] = "active"
    seasons: list[Literal["spring", "summer", "autumn", "winter"]] = []
    summary: str = Field(min_length=10, max_length=400)
    description: str = Field(min_length=20)
    hero_image: str = Field(min_length=3, max_length=255)
    highlights: list[str] = []
    includes: list[str] = []
    excludes: list[str] = []
    itinerary: list[dict[str, Any]] = []
    duration_days: int = Field(ge=1, le=60)
    max_group_size: int = Field(ge=1, le=40)
    base_price_cents: int = Field(ge=0)
    is_published: bool = True
    sort_weight: int = 0


class DepartureCreate(BaseModel):
    start_date: date
    end_date: date
    price_cents: int = Field(ge=0)
    capacity: int = Field(ge=1, le=40)
    status: Literal["scheduled", "guaranteed", "sold_out", "cancelled"] = "scheduled"


class DepartureUpdate(BaseModel):
    price_cents: int | None = Field(default=None, ge=0)
    capacity: int | None = Field(default=None, ge=1, le=40)
    status: Literal["scheduled", "guaranteed", "sold_out", "cancelled"] | None = None


class PromoUpsert(BaseModel):
    code: str = Field(min_length=3, max_length=40)
    kind: Literal["percent", "fixed"]
    value: int = Field(ge=1)
    min_subtotal_cents: int = 0
    max_uses: int | None = Field(default=None, ge=1)
    valid_from: datetime | None = None
    valid_until: datetime | None = None
    trip_ids: list[str] = []
    is_active: bool = True


class PromoOut(BaseModel):
    model_config = ORM
    code: str
    kind: str
    value: int
    min_subtotal_cents: int
    max_uses: int | None
    uses: int
    is_active: bool
    valid_until: datetime | None


class ReviewModeration(BaseModel):
    status: Literal["published", "rejected"]


class RefundRequest(BaseModel):
    amount_cents: int | None = Field(default=None, ge=1)
    reason: str | None = Field(default=None, max_length=255)


class AdminBookingRow(BookingOut):
    user_email: str | None = None


class AdminBookingList(BaseModel):
    items: list[AdminBookingRow]
    total: int
    page: int
    per_page: int


class MetricsResponse(BaseModel):
    generated_at: datetime
    currency: str
    revenue_confirmed_cents: int
    revenue_last_30_days_cents: int
    refunded_cents: int
    bookings_by_status: dict[str, int]
    bookings_last_30_days: int
    average_order_value_cents: int
    conversion_rate: float
    seats_sold: int
    seats_capacity_upcoming: int
    occupancy_rate: float
    top_trips: list[dict[str, Any]]
    upcoming_departures_at_risk: list[dict[str, Any]]
    newsletter_subscribers: int
    reviews_pending: int
