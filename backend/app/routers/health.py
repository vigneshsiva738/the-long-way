"""Liveness and readiness probes."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter
from sqlalchemy import text

from ..config import settings
from ..deps import DbSession

router = APIRouter(tags=["ops"])


@router.get("/health", summary="Liveness")
def health():
    return {
        "status": "ok",
        "service": settings.app_name,
        "environment": settings.environment,
        "time": datetime.now(timezone.utc),
    }


@router.get("/ready", summary="Readiness (checks the database)")
def ready(db: DbSession):
    try:
        db.execute(text("SELECT 1"))
    except Exception as exc:  # pragma: no cover
        return {"status": "degraded", "database": f"error: {type(exc).__name__}"}
    return {"status": "ready", "database": "ok"}
