"""Idempotent demo seed: catalogue, departures, promo codes, staff + demo data."""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .config import settings
from .models import (
    Booking,
    Departure,
    Payment,
    PromoCode,
    Review,
    Trip,
    User,
)
from .security import hash_password
from .services.catalog import recalc_trip_rating

log = logging.getLogger("app.seed")

TRIPS = [
    {
        "id": "patagonia",
        "slug": "patagonia",
        "title": "The Patagonia Traverse",
        "destination": "Patagonia",
        "country": "Chile & Argentina",
        "category": "mountains",
        "pace": "active",
        "seasons": ["summer", "autumn"],
        "base_price_cents": 429000,
        "duration_days": 12,
        "max_group_size": 12,
        "sort_weight": 1,
        "hero_image": "assets/patagonia.jpg",
        "summary": "Granite towers, turquoise glacial lakes and wild campsites beneath the Southern Ice Field.",
        "description": (
            "Twelve days from El Chaltén to Torres del Paine, walking the classic trails "
            "before the crowds wake up and camping where the views are. We keep the "
            "group at twelve so the trail stays quiet and the decisions stay flexible."
        ),
        "highlights": [
            "Sunrise at Laguna de los Tres",
            "Grey Glacier boat crossing",
            "Asado under the stars",
            "Base of the Towers hike",
        ],
        "includes": [
            "11 nights accommodation",
            "All ground transport",
            "Local guide & cook",
            "Park fees & boat crossings",
            "Most meals",
        ],
        "excludes": ["International flights", "Travel insurance", "Personal gear hire"],
        "itinerary": [
            {
                "label": "Days 1–3",
                "title": "Into the wind",
                "body": "Arrive in El Chaltén, meet your guide, warm up on the Laguna de los Tres trail.",
            },
            {
                "label": "Days 4–7",
                "title": "Glaciers & passes",
                "body": "Cross into Chile, boat across Lago Grey, camp beneath the granite towers.",
            },
            {
                "label": "Days 8–12",
                "title": "The far south",
                "body": "Torres del Paine's W-trek highlights, a final asado, transfer to Punta Arenas.",
            },
        ],
    },
    {
        "id": "dolomites",
        "slug": "dolomites",
        "title": "Dolomites Alpine Passes",
        "destination": "Dolomites",
        "country": "Italy",
        "category": "mountains",
        "pace": "active",
        "seasons": ["summer", "autumn"],
        "base_price_cents": 318000,
        "duration_days": 8,
        "max_group_size": 10,
        "sort_weight": 2,
        "hero_image": "assets/dolomites.jpg",
        "summary": "Hut-to-hut trails through pale limestone peaks, with long lunches in mountain rifugi.",
        "description": (
            "Eight days linking the Alta Via's best stages without the crowds: dawn starts, "
            "rifugi lunches, and evenings on terraces as the peaks turn pink."
        ),
        "highlights": ["Tre Cime loop", "Rifugi nights", "Via ferrata (optional)", "Val di Funes sunrise"],
        "includes": [
            "7 nights mountain huts",
            "Luggage transfer",
            "Certified alpine guide",
            "Half-board meals",
            "Train & bus transfers",
        ],
        "excludes": ["Flights", "Via ferrata kit hire", "Lunches"],
        "itinerary": [
            {
                "label": "Days 1–3",
                "title": "Tre Cime",
                "body": "Warm-up ridges and the classic Tre Cime circuit, sleeping in rifugi.",
            },
            {
                "label": "Days 4–6",
                "title": "Alta Via stages",
                "body": "The quiet heart of the route: limestone spires, ladders and long traverses.",
            },
            {
                "label": "Days 7–8",
                "title": "Val di Funes",
                "body": "Sunrise over the Odle, then a slow descent to Bolzano.",
            },
        ],
    },
    {
        "id": "morocco",
        "slug": "morocco",
        "title": "Sahara & Atlas",
        "destination": "Merzouga & Atlas",
        "country": "Morocco",
        "category": "desert",
        "pace": "slow",
        "seasons": ["spring", "autumn", "winter"],
        "base_price_cents": 265000,
        "duration_days": 9,
        "max_group_size": 12,
        "sort_weight": 3,
        "hero_image": "assets/morocco.jpg",
        "summary": "Cedar forests and Berber villages to two nights camping in the high dunes of Erg Chebbi.",
        "description": (
            "Nine days from Marrakech over the High Atlas to the Sahara, led by guides born in "
            "the sand. Two nights in the dunes, one cooking workshop, zero hurry."
        ),
        "highlights": [
            "Two nights in Erg Chebbi",
            "Todra Gorge walk",
            "Aït Ben Haddou",
            "Berber cooking night",
        ],
        "includes": [
            "8 nights incl. desert camp",
            "4x4 & camel support",
            "Local Berber guide",
            "Most meals",
            "Cooking workshop",
        ],
        "excludes": ["Flights", "Dinners in Marrakech", "Tips"],
        "itinerary": [
            {
                "label": "Days 1–3",
                "title": "Over the Atlas",
                "body": "Marrakech, the Tizi n'Tichka pass and Aït Ben Haddou.",
            },
            {
                "label": "Days 4–6",
                "title": "Into the sand",
                "body": "Camel caravan into Erg Chebbi, two nights under canvas, sunrise on the crest.",
            },
            {
                "label": "Days 7–9",
                "title": "Oases home",
                "body": "Todra Gorge, palmeraies, and a slow return via the Draa valley.",
            },
        ],
    },
    {
        "id": "japan",
        "slug": "japan",
        "title": "Japan, Off the Map",
        "destination": "Kyoto & Japanese Alps",
        "country": "Japan",
        "category": "culture",
        "pace": "slow",
        "seasons": ["spring", "autumn"],
        "base_price_cents": 489000,
        "duration_days": 11,
        "max_group_size": 10,
        "sort_weight": 4,
        "hero_image": "assets/japan.jpg",
        "summary": "Temples before the crowds, a mountain ryokan, and the old Nakasendo post road.",
        "description": (
            "Eleven days between Kyoto and the Alps: early temple mornings, a night in a "
            "century-old ryokan, and the Nakasendo walked end to end with a local historian."
        ),
        "highlights": [
            "Fushimi Inari at dawn",
            "Nakasendo post towns",
            "Ryokan onsen night",
            "Kaiseki dinner",
        ],
        "includes": [
            "10 nights incl. ryokan",
            "Rail pass & transfers",
            "Bilingual local guide",
            "Onsen & tea ceremony",
            "Breakfast daily",
        ],
        "excludes": ["Flights", "Most dinners", "Optional workshops"],
        "itinerary": [
            {
                "label": "Days 1–4",
                "title": "Kyoto, early",
                "body": "Temple gardens before opening, a tea ceremony, and Nishiki market.",
            },
            {
                "label": "Days 5–8",
                "title": "The Nakasendo",
                "body": "Walk between preserved Edo-era post towns, staying in family inns.",
            },
            {
                "label": "Days 9–11",
                "title": "Japanese Alps",
                "body": "A mountain ryokan, onsen mornings and the Kamikochi valley.",
            },
        ],
    },
    {
        "id": "iceland",
        "slug": "iceland",
        "title": "Iceland: Ring of Fire",
        "destination": "South Coast",
        "country": "Iceland",
        "category": "coast",
        "pace": "wild",
        "seasons": ["summer", "winter"],
        "base_price_cents": 369000,
        "duration_days": 7,
        "max_group_size": 12,
        "sort_weight": 5,
        "hero_image": "assets/iceland.jpg",
        "summary": "Black sand beaches, glacier lagoons, hot springs and a night under the aurora.",
        "description": (
            "Seven days on the south coast in a super-jeep: basalt cliffs, ice caves in winter, "
            "glacier walks, and hot rivers you'll have to yourself."
        ),
        "highlights": ["Jökulsárlón lagoon", "Reynisfjara basalt", "Glacier walk", "Aurora night"],
        "includes": [
            "6 nights accommodation",
            "Super-jeep transport",
            "Glacier walk & guidance",
            "Thermal baths entry",
            "Breakfast daily",
        ],
        "excludes": ["Flights", "Dinners", "Camera rental"],
        "itinerary": [
            {
                "label": "Days 1–2",
                "title": "Waterfalls & black sand",
                "body": "Seljalandsfoss, Skógafoss and the basalt columns at Reynisfjara.",
            },
            {
                "label": "Days 3–5",
                "title": "Ice",
                "body": "Glacier lagoon, an ice cave or a glacier walk, and the Diamond Beach.",
            },
            {
                "label": "Days 6–7",
                "title": "Fire",
                "body": "Geothermal valleys, a hot river hike, and one last aurora watch.",
            },
        ],
    },
    {
        "id": "azores",
        "slug": "azores",
        "title": "Azores: Atlantic Wilds",
        "destination": "São Miguel & Pico",
        "country": "Portugal",
        "category": "mountains",
        "pace": "wild",
        "seasons": ["spring", "summer"],
        "base_price_cents": 294000,
        "duration_days": 8,
        "max_group_size": 10,
        "sort_weight": 6,
        "hero_image": "assets/azores.jpg",
        "summary": "Emerald crater lakes, whale watching with local biologists and summit trails above the clouds.",
        "description": (
            "Eight days across two islands: crater lakes, thermal pools, a whale-watching "
            "crossing with marine biologists and the climb up Pico at sunrise."
        ),
        "highlights": [
            "Sete Cidades crater",
            "Whale watching",
            "Pico summit at dawn",
            "Caldeira hot springs",
        ],
        "includes": [
            "7 nights accommodation",
            "Inter-island flights",
            "Marine biologist guide",
            "Whale watching trip",
            "Most meals",
        ],
        "excludes": ["Flights to the Azores", "Some dinners", "Bike hire"],
        "itinerary": [
            {
                "label": "Days 1–3",
                "title": "São Miguel",
                "body": "Sete Cidades, Furnas hot springs and a coasteering afternoon.",
            },
            {
                "label": "Days 4–6",
                "title": "Pico",
                "body": "Island hop, whale watch with biologists, then summit Portugal's highest peak.",
            },
            {
                "label": "Days 7–8",
                "title": "Vineyards",
                "body": "UNESCO lava-field vineyards, a tasting, and the flight home.",
            },
        ],
    },
]


def _departure_plan(index: int) -> list[tuple[int, int, int, str]]:
    """(days_from_today, capacity, seats_taken, status) per trip - deterministic."""
    offsets = [34, 61, 96] if index % 2 == 0 else [41, 75, 118]
    return [
        (offsets[0], 12, 9 if index % 3 == 0 else 7, "guaranteed"),
        (offsets[1], 12, 8, "scheduled"),
        (offsets[2], 12, 2, "scheduled"),
    ]


def ensure_admin(db: Session) -> bool:
    """Bootstrap the staff account even on an existing database (idempotent)."""
    existing = db.execute(select(User).where(User.email == settings.admin_email)).scalar_one_or_none()
    if existing:
        if existing.role != "admin":
            existing.role = "admin"
            db.flush()
            return True
        return False
    db.add(
        User(
            email=settings.admin_email,
            password_hash=hash_password(settings.admin_password),
            full_name="Ops Desk",
            role="admin",
        )
    )
    db.flush()
    log.info("admin_bootstrapped", extra={"email": settings.admin_email})
    return True


def seed_if_empty(db: Session) -> bool:
    if db.execute(select(func.count(Trip.id))).scalar_one() > 0:
        return False

    today = date.today()
    for index, spec in enumerate(TRIPS):
        trip = Trip(
            **{k: v for k, v in spec.items() if k not in {"base_price_cents"}},
            base_price_cents=spec["base_price_cents"],
            rating_avg=0.0,
            rating_count=0,
            is_published=True,
        )
        db.add(trip)
        for offset, capacity, taken, status in _departure_plan(index):
            start = today + timedelta(days=offset)
            db.add(
                Departure(
                    trip_id=trip.id,
                    start_date=start,
                    end_date=start + timedelta(days=spec["duration_days"] - 1),
                    price_cents=spec["base_price_cents"],
                    capacity=capacity,
                    seats_taken=taken,
                    status=status,
                )
            )

    # Staff + demo customers -------------------------------------------------
    staff = User(
        email=settings.admin_email,
        password_hash=hash_password(settings.admin_password),
        full_name="Ops Desk",
        role="admin",
        marketing_opt_in=False,
    )
    db.add(staff)

    demo_customers = [
        (
            "maya@example.com",
            "Maya Kapoor",
            "Patagonia Traverse · Nov 2026",
            5,
            "Twelve strangers became friends by day four",
            "patagonia",
        ),
        (
            "daniel@example.com",
            "Daniel Meyer",
            "Sahara & Atlas · Mar 2026",
            5,
            "Watching the sunrise from a dune, completely alone",
            "morocco",
        ),
        (
            "lucia@example.com",
            "Lucia Ferrer",
            "Japan, Off the Map · Oct 2026",
            5,
            "By the first dinner in Kyoto nobody cared where anyone came from",
            "japan",
        ),
    ]
    for idx, (email, name, _ctx, rating, headline, trip_slug) in enumerate(demo_customers):
        user = User(
            email=email,
            password_hash=hash_password("Traveller2027!"),
            full_name=name,
            role="customer",
            marketing_opt_in=True,
        )
        db.add(user)
        db.flush()

        trip = db.get(Trip, trip_slug)
        departure = db.execute(select(Departure).where(Departure.trip_id == trip_slug)).scalars().first()
        today - timedelta(days=45)
        booking = Booking(
            reference=f"TLW-{trip_slug[:3].upper()}{100 + idx:03d}",
            user_id=user.id,
            trip_id=trip.id,
            departure_id=departure.id,
            travellers=2,
            contact_name=name,
            contact_email=email,
            subtotal_cents=trip.base_price_cents * 2,
            discount_cents=0,
            tax_cents=round(trip.base_price_cents * 2 * settings.tax_rate_bps / 10000),
            total_cents=trip.base_price_cents * 2
            + round(trip.base_price_cents * 2 * settings.tax_rate_bps / 10000),
            currency=settings.currency,
            status="completed",
            payment_status="paid",
            confirmed_at=datetime.now(UTC) - timedelta(days=120),
            policy_snapshot=[],
        )
        db.add(booking)
        db.flush()
        db.add(
            Payment(
                booking_id=booking.id,
                provider="sandbox",
                provider_ref=f"sbx_pi_seed{booking.reference}",
                amount_cents=booking.total_cents,
                currency=settings.currency,
                status="succeeded",
                method="card",
            )
        )
        db.add(
            Review(
                trip_id=trip.id,
                user_id=user.id,
                booking_id=booking.id,
                rating=rating,
                title=headline,
                body=(
                    "The small-group format is the whole thing: enough people for good dinners, few "
                    "enough to change plans when the weather does. Our guide grew up two valleys over "
                    "and it showed every single day."
                ),
                status="published",
                verified=True,
            )
        )

    db.add_all(
        [
            PromoCode(
                code="LONGWAY10",
                kind="percent",
                value=1000,
                min_subtotal_cents=200000,
                max_uses=200,
                uses=14,
                is_active=True,
                trip_ids=[],
            ),
            PromoCode(
                code="FIELDNOTES50",
                kind="fixed",
                value=50000,
                min_subtotal_cents=300000,
                max_uses=50,
                uses=3,
                is_active=True,
                trip_ids=["japan", "iceland"],
            ),
        ]
    )

    db.flush()
    for spec in TRIPS:
        recalc_trip_rating(db, spec["id"])
    db.flush()
    log.info("seed_created")
    return True


if __name__ == "__main__":  # python -m app.seed — run once per database, before the API starts
    from .database import SessionLocal, init_db

    init_db()
    with SessionLocal() as session:
        created = seed_if_empty(session)
        ensure_admin(session)
        session.commit()
    print("seeded catalogue" if created else "catalogue already present", "· admin ensured")
