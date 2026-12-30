# The Long Way — travel platform (full stack)

Previously this repo was only the marketing page. It is now a complete
product: a cinematic front-end **plus** a booking backend with real inventory,
payments, refunds, reviews and an admin API.

```
travel-site/
├── index.html        ← landing page (now API-driven)
├── styles.css
├── script.js         ← catalogue hydration + all original interactions
├── booking.js        ← checkout, auth, my-bookings, newsletter
├── assets/           ← 8 generated destination images
├── backend/          ← FastAPI app, tests, docs  (see backend/README.md)
├── Dockerfile
└── docker-compose.yml
```

## Run it

```bash
cd backend
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8001
```

| URL | What |
| --- | --- |
| `http://localhost:8001` | the site, with live availability and working checkout |
| `http://localhost:8001/docs` | Swagger UI for all 44 API operations |
| `http://localhost:8001/api/v1/health` | liveness probe |

Seeded on first boot: 6 journeys × 3 departures, 2 promo codes, 3 published
reviews and staff login `ops@thelongway.co` / `ChangeMe2027!`
(customer demo: `maya@example.com` / `Traveller2027!`).

## What the backend does

* **Auth** — bcrypt + JWT access tokens with rotating refresh tokens stored hashed.
* **Inventory** — atomic seat holds (`seats_taken + n <= capacity`), no overselling;
  a 10-thread race test proves it.
* **Pricing** — quotes with promo codes (percent/fixed, trip-scoped, capped),
  basis-point tax, deposit option, policy snapshot per booking.
* **Payments** — provider-agnostic intents, sandbox checkout, HMAC-signed and
  replay-safe webhooks, partial/full refunds.
* **Cancellation** — policy bands (60+ days full, 30–59 half, <30 none) auto-refunded
  and seats returned to inventory.
* **Reviews** — verified-purchase only, moderated, ratings recalculated.
* **Admin** — revenue dashboard, booking search, refunds, trip/departure/promo CRUD,
  moderation queue, audit trail, maintenance jobs.
* **Ops** — request IDs, structured logs, security headers, rate limits, health/ready,
  53 passing tests, Docker + compose, OpenAPI export.

Helpers: `POST /api/v1/quotes` for price previews, `GET /api/v1/trips/{slug}/availability?month=YYYY-MM`
for the availability calendar, `GET /api/v1/bookings/{reference}/receipt` for receipts.

## Try the flow in the browser

1. Open a journey card → **Check Dates** → pick a departure.
2. Watch the live quote update: travellers, promo `LONGWAY10`, tax, deposit.
3. Fill name/email/password → **Reserve & pay** (sandbox card always approves).
4. You get a `TLW-XXXXXX` reference; **View my bookings** to see it, then cancel
   to watch the policy refund land.

The page degrades gracefully: with no API reachable (e.g. opening `index.html`
from disk) it falls back to the static catalogue.
