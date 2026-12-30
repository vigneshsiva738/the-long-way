# The Long Way — Full Stack

Small-group adventure travel platform: a cinematic marketing site **plus** a
production-shaped booking backend (auth, inventory, payments, refunds,
reviews, admin, webhooks, tests).

```
travel-site/
├── index.html  styles.css  script.js  booking.js   ← marketing site (same-origin)
├── assets/                                        ← generated imagery
├── Dockerfile  docker-compose.yml                 ← container deploy
└── backend/
    ├── app/
    │   ├── main.py            app factory, middleware, static frontend mount
    │   ├── config.py          env-driven settings (dev → prod)
    │   ├── database.py        SQLAlchemy engine/session (SQLite or Postgres)
    │   ├── models.py          users, trips, departures, bookings, payments…
    │   ├── schemas.py         Pydantic request/response contracts
    │   ├── security.py        bcrypt, JWT, refresh-token hashing, HMAC
    │   ├── errors.py          one error envelope for the whole API
    │   ├── deps.py            auth/role/pagination dependencies
    │   ├── ratelimit.py       per-IP limits on abuse-prone routes
    │   ├── seed.py            idempotent demo catalogue + staff user
    │   ├── routers/           auth, trips, bookings, webhooks, admin, ops
    │   └── services/          pricing, booking engine, payments, email, catalogue
    ├── tests/                 53 pytest cases (incl. oversell race)
    ├── requirements.txt
    └── .env.example
```

## Quick start

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8001 --host 0.0.0.0
```

* Site: <http://localhost:8001>
* OpenAPI / Swagger: <http://localhost:8001/docs>
* ReDoc: <http://localhost:8001/redoc>

The database is created and seeded on first boot (`SEED_ON_STARTUP=true`):
6 journeys × 3 departures, 3 published reviews, 2 promo codes, and a staff
account at `ADMIN_EMAIL` / `ADMIN_PASSWORD`.

Demo credentials: `ops@thelongway.co` / `ChangeMe2027!` (admin) and
`maya@example.com` / `Traveller2027!` (customer).

## API surface (`/api/v1`)

| Area | Endpoints |
| --- | --- |
| Ops | `GET /health`, `GET /ready`, `GET /site` |
| Auth | `POST /auth/register`, `POST /auth/login`, `POST /auth/refresh`, `POST /auth/logout`, `GET/PATCH /auth/me` |
| Catalogue | `GET /trips` (search, filter, sort, paginate, facets), `GET /trips/{slug}`, `GET /trips/{slug}/availability?month=YYYY-MM`, `GET /trips/{slug}/reviews` |
| Commerce | `POST /quotes`, `GET /promo/{code}`, `POST /bookings`, `GET /bookings`, `GET /bookings/{reference}`, `POST /bookings/{reference}/payments/{payment_id}/confirm`, `POST /bookings/{reference}/cancel`, `GET /bookings/{reference}/receipt` |
| Reviews | `POST /reviews` (verified purchase only) |
| Marketing | `POST /newsletter` |
| Webhooks | `POST /webhooks/payments` (HMAC-SHA256, idempotent) |
| Admin | `GET /admin/metrics`, `GET /admin/bookings`, `POST /admin/bookings/{ref}/refund`, `POST /admin/bookings/{ref}/cancel`, trip + departure CRUD, promo CRUD, review moderation, `POST /admin/maintenance/expire-holds`, newsletter export, audit trail |

Interactive docs at `/docs` are the source of truth for payload shapes.

## Booking engine design

1. **Quote** (`POST /quotes`) → deterministic breakdown: unit price × travellers,
   promo discount (percent/fixed, trip-scoped, capped uses), tax in basis points,
   deposit option. No side effects.
2. **Hold** (`POST /bookings`) → seats are claimed with one conditional UPDATE:
   `UPDATE departures SET seats_taken = seats_taken + :n
    WHERE id = :id AND seats_taken + :n <= capacity AND status IN ('scheduled','guaranteed')`.
   If `rowcount != 1`, the request fails with `409 insufficient_availability`.
   **No overselling, even under parallel load** — proven by `test_concurrency.py`.
   A payment intent is created and the booking is `pending` with a 30-minute hold.
3. **Confirm** → either the sandbox confirm endpoint or a signed
   `payment_intent.succeeded` webhook flips the booking to `confirmed`, writes an
   audit row, and fires receipt + confirmation emails.
4. **Cancel** → refund is computed from the policy snapshot taken at booking time
   (60+ days: 100 %, 30–59: 50 %, <30: 0 %), paid out per payment, seats returned.
5. **Housekeeping** → `expire_stale_holds()` releases holds; `/admin/maintenance/expire-holds`
   is safe to run from cron.

Money is **integer cents** everywhere; the frontend formats. Status enums are
enforced by database CHECK constraints as well as Pydantic.

## Security

* bcrypt (cost 12) password hashing, 72-byte guard, strength policy.
* Short-lived JWT access tokens (30 min) + rotating opaque refresh tokens
  (only SHA-256 hashes stored; replay burns the old token).
* Role-based access (`customer` / `admin` / `support`), 403 on escalation.
* Per-IP rate limiting on auth, checkout and quote endpoints.
* HMAC-signed, replay-safe webhooks (unique `(provider, event_id)`).
* Uniform error envelope; no account enumeration on login; security headers
  (`nosniff`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`).
* CORS restricted to configured origins; request IDs on every response.
* Audit log for every booking/trip/refund mutation.

## Frontend wiring

`booking.js` talks to the API on the same origin:

* journey cards hydrate from `GET /trips` (falls back to the static catalogue if
  the API is offline, so the page still works as a pure static site),
* the trip modal fetches departures, prices live via `POST /quotes`,
* checkout registers/signs in, creates the booking with an `Idempotency-Key`,
  confirms the sandbox payment and shows the reference,
* “My bookings” lists `GET /bookings` with one-click cancellation and refund
  amounts,
* the Field Notes form posts to `POST /newsletter`.

## Tests

```bash
cd backend && python -m pytest -q      # 53 passed
```

Coverage includes auth rotation, catalogue filters, quote maths, idempotent
checkout, insufficient inventory, refund bands, cross-account access, webhook
signature/idempotency, admin RBAC, moderation, and a 10-thread oversell race.

## Deploy

```bash
export JWT_SECRET=$(python -c "import secrets; print(secrets.token_urlsafe(48))")
export POSTGRES_PASSWORD=…  ADMIN_PASSWORD=…  ADMIN_EMAIL=…
docker compose up --build -d
```

Then point your payment provider's webhook at
`https://your-domain/api/v1/webhooks/payments` with the shared
`PAYMENT_WEBHOOK_SECRET`, and swap `PAYMENT_PROVIDER=stripe` once
`services/payments.py::StripeProvider` is implemented (the interface already
matches: intent → client secret → signed webhook → refund).

### Production checklist

- [ ] `JWT_SECRET` set to 48+ random bytes (startup refuses dev default in prod)
- [ ] Postgres URL + automated backups
- [ ] Redis-backed rate-limit storage (`ratelimit.py`) across replicas
- [ ] Real email driver (SES/Postmark/Resend) in `services/notifications.py`
- [ ] Real payment provider + webhook secret rotation
- [ ] Alembic migrations instead of `create_all` for schema changes
- [ ] Centralised logs/traces (request IDs already emitted), uptime probes on `/ready`
