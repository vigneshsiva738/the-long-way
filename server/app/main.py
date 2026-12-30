"""The Long Way — application entrypoint.

Run locally:  uvicorn app.main:app --reload --port 8001   (from /backend)
Docs:         http://localhost:8001/docs
"""

from __future__ import annotations

import logging
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from slowapi.errors import RateLimitExceeded
from starlette.middleware.base import BaseHTTPMiddleware

from .config import settings
from .database import SessionLocal, init_db
from .errors import register_error_handlers
from .ratelimit import limiter
from .routers import admin, auth, bookings, engagement, health, trips, webhooks

logging.basicConfig(
    level=settings.log_level,
    format='{"ts":"%(asctime)s","level":"%(levelname)s","logger":"%(name)s","msg":"%(message)s"}',
)
log = logging.getLogger("app")


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Attaches a request id, logs a structured access line, sets safety headers."""

    async def dispatch(self, request: Request, call_next):
        request_id = request.headers.get("x-request-id") or uuid.uuid4().hex[:16]
        request.state.request_id = request_id
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            log.exception("request_failed", extra={"request_id": request_id, "path": request.url.path})
            raise
        duration_ms = round((time.perf_counter() - started) * 1000, 2)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Response-Time-ms"] = str(duration_ms)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
        if request.url.path.startswith(settings.api_prefix):
            log.info(
                "request",
                extra={
                    "request_id": request_id,
                    "method": request.method,
                    "path": request.url.path,
                    "status": response.status_code,
                    "ms": duration_ms,
                },
            )
        return response


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.validate_for_production()
    init_db()
    if settings.seed_on_startup:
        from .seed import ensure_admin, seed_if_empty

        with SessionLocal() as session:
            created = seed_if_empty(session)
            ensure_admin(session)
            session.commit()
        if created:
            log.info("seed_completed")
    log.info("startup_complete", extra={"environment": settings.environment})
    yield
    log.info("shutdown")


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        description=(
            "Booking, payments, inventory and back-office API for The Long Way.\n\n"
            "**Auth**: `POST /api/v1/auth/login` then send `Authorization: Bearer <access_token>`.\n\n"
            "**Errors** use one envelope: `{error: {code, message, details, request_id}}`.\n\n"
            "**Money** is always integer minor units (cents)."
        ),
        lifespan=lifespan,
        docs_url=None if settings.is_production else "/docs",
        redoc_url=None if settings.is_production else "/redoc",
        openapi_url=None if settings.is_production else "/openapi.json",
        contact={"name": "The Long Way Engineering", "email": "eng@thelongway.co"},
        license_info={"name": "Proprietary"},
    )

    app.state.limiter = limiter
    register_error_handlers(app)
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(GZipMiddleware, minimum_size=1024)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Request-ID"],
        expose_headers=["X-Request-ID", "X-Response-Time-ms", "Retry-After"],
        max_age=600,
    )

    @app.exception_handler(RateLimitExceeded)
    async def _rate_limited(request: Request, exc: RateLimitExceeded):
        request_id = getattr(request.state, "request_id", "-")
        return JSONResponse(
            status_code=429,
            content={
                "error": {
                    "code": "rate_limited",
                    "message": "Too many requests. Please slow down.",
                    "details": {"limit": str(exc.detail)},
                    "request_id": request_id,
                }
            },
            headers={"Retry-After": "60"},
        )

    for module in (health, auth, trips, bookings, webhooks, engagement, admin):
        app.include_router(module.router, prefix=settings.api_prefix)

    _mount_frontend(app)
    return app


def _mount_frontend(app: FastAPI) -> None:
    """Serve `client/` from the same origin (single-origin dev/demo deployments).

    Set SERVE_FRONTEND=false to run the API headless, e.g. when the static
    client is hosted on Netlify/Vercel and points at this API by URL.
    """
    if not settings.serve_frontend:
        return
    client_dir = Path(settings.client_dir)
    index = client_dir / "index.html"
    if not index.exists():
        log.warning("client_build_missing", extra={"client_dir": str(client_dir)})
        return

    assets_dir = client_dir / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    # Top-level static files (styles.css, script.js, booking.js, icons…)
    for entry in sorted(client_dir.iterdir()):
        if entry.is_file() and entry.name != "index.html":
            app.add_api_route(f"/{entry.name}", _file_route(entry), include_in_schema=False)

    @app.get("/", include_in_schema=False)
    def homepage():
        return FileResponse(index, headers={"Cache-Control": "no-cache"})

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa_fallback(full_path: str):
        if full_path.startswith(("api/", "docs", "openapi", "redoc")):
            return JSONResponse(
                {"error": {"code": "not_found", "message": "No such endpoint."}}, status_code=404
            )
        candidate = (client_dir / full_path).resolve()
        if candidate.is_file() and client_dir.resolve() in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(index, headers={"Cache-Control": "no-cache"})


def _file_route(path):
    def _serve():
        return FileResponse(path, headers={"Cache-Control": "no-cache"})

    return _serve


app = create_app()
