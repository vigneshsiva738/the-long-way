# Security policy

## Reporting a vulnerability

Please do not open a public issue for a security problem. Email
**ops@thelongway.co** with a description, reproduction steps and the affected
version or commit. You will get an acknowledgement within two working days.

## Scope

In scope: the API in `server/`, the static client in `client/`, the Docker image
and compose file. Out of scope: the demo accounts and seeded data, and any
deployment you run yourself with default secrets.

## Secrets

Never deploy with the development defaults. In `ENVIRONMENT=production` the API
refuses to start with a short or default `JWT_SECRET`, a default
`ADMIN_PASSWORD`, or a default `PAYMENT_WEBHOOK_SECRET` (see `server/README.md`).
