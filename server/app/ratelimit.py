"""Per-IP rate limiting (slowapi). Only applied to abuse-prone endpoints."""

from __future__ import annotations

from slowapi import Limiter
from slowapi.util import get_remote_address

limiter = Limiter(
    key_func=get_remote_address,
    headers_enabled=True,
    storage_uri="memory://",
)
