# The Long Way

Small-group adventure travel platform — a cinematic marketing site and a
production-shaped booking API, in one monorepo.

```
the-long-way/
├── client/                  # static front end (no build step)
│   ├── index.html           # landing page: hero, search dock, journeys, trip finder…
│   ├── styles.css           # design system (midnight / bone / signal lime)
│   ├── script.js            # catalogue hydration + page interactions
│   ├── booking.js           # checkout, auth, "my bookings", newsletter
│   └── assets/              # 8 destination photographs
│
├── server/                  # FastAPI application
│   ├── app/
│   │   ├── main.py          # app factory, middleware, serves ../client
│   │   ├── config.py        # env-driven settings (dev → prod)
│   │   ├── database.py      # SQLAlchemy engine/session (SQLite or Postgres)
│   │   ├── models.py        # users, trips, departures, bookings, payments…
│   │   ├── schemas.py       # Pydantic contracts
│   │   ├── security.py      # bcrypt, JWT, refresh-token hashing, HMAC
│   │   ├── errors.py        # one error envelope for the whole API
│   │   ├── deps.py          # auth / roles / pagination dependencies
│   │   ├── ratelimit.py     # per-IP limits on abuse-prone routes
│   │   ├── seed.py          # idempotent demo catalogue + staff user
│   │   ├── routers/         # auth, trips, bookings, webhooks, admin, ops
│   │   └── services/        # pricing, booking engine, payments, email, catalogue
│   ├── tests/               # 58 pytest cases (incl. an oversell race)
│   ├── requirements.txt
│   ├── Makefile
│   ├── openapi.json
│   └── README.md            # API deep-dive (design, security, production checklist)
│
├── Dockerfile               # one image: API + client on :8001
├── docker-compose.yml       # API + Postgres
└── .env.example             # copy to server/.env
```

## Quick start (one command set)

```bash
cd server
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8001
```

The API also serves `../client`, so a single origin gives you:

| URL | What |
| --- | --- |
| `http://localhost:8001` | the site, with live availability and working checkout |
| `http://localhost:8001/docs` | Swagger UI for all 44 API operations |
| `http://localhost:8001/api/v1/health` | liveness probe |

First boot seeds 6 journeys × 3 departures, 2 promo codes, 3 published reviews:

* admin — `ops@thelongway.co` / `ChangeMe2027!`
* customer — `maya@example.com` / `Traveller2027!`

## Development

All changes follow [`docs/DEV_LOOP.md`](docs/DEV_LOOP.md): one branch per change,
merged to `main` with `--no-ff`, and `make -C server gate` green before every push.

```bash
make -C server install   # venv + pinned dependencies
make -C server gate      # ruff check + ruff format --check + pytest + client tests
```

## Split hosting (client and server apart)

The client is plain HTML/CSS/JS — drop `client/` on Netlify, Vercel, S3 or
GitHub Pages and point it at any API URL:

```html
<!-- client/index.html -->
<html lang="en" data-api-base="https://api.your-domain.com/api/v1">
```

or, before the scripts load: `window.TLW_API_BASE = 'https://api.your-domain.com/api/v1';`

On the server side set `SERVE_FRONTEND=false`, and add the client's origin to
`CORS_ORIGINS`. With no API reachable the client falls back to its built-in
static catalogue, so the page still works as a brochure.

### Deploy the API

```bash
export JWT_SECRET=$(python -c "import secrets; print(secrets.token_urlsafe(48))")
export POSTGRES_PASSWORD=…  ADMIN_PASSWORD=…  ADMIN_EMAIL=…
docker compose up --build -d
```

## What the backend does

* **Auth** — bcrypt + JWT access tokens with rotating refresh tokens stored hashed
* **Inventory** — atomic seat holds (`seats_taken + n <= capacity`), verified by a
  10-thread race test so a departure can never be oversold
* **Pricing** — quotes with promo codes (percent/fixed, trip-scoped, capped),
  basis-point tax, deposit options, policy snapshot per booking
* **Payments** — provider-agnostic intents, sandbox checkout, HMAC-signed
  idempotent webhooks, partial and full refunds
* **Cancellation** — policy bands (60+ days full, 30–59 half, <30 none) refunded
  automatically, seats returned to inventory
* **Reviews** — verified-purchase only, moderated, ratings recalculated
* **Admin** — revenue/occupancy dashboard, booking search, refunds,
  trip/departure/promo CRUD, moderation queue, audit trail, maintenance jobs
* **Ops** — request IDs, structured logs, security headers, rate limits,
  health/ready probes, 58 tests, Docker image, OpenAPI export

Full details, endpoint table and production checklist: [`server/README.md`](server/README.md).

## Try the booking flow

1. Open a journey card → **Check Dates** → pick a departure
2. Watch the live quote (travellers, promo `LONGWAY10`, tax, deposit option)
3. Fill name/email/password → **Reserve & pay** (sandbox card always approves)
4. You get a `TLW-XXXXXX` reference — **View my bookings** to cancel and see the
   policy refund calculated

Photography in `client/assets/` is AI-generated for demonstration purposes.
