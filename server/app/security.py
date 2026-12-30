"""Password hashing, JWT issuing/verification and opaque token helpers."""
from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

import bcrypt
import jwt

from .config import settings

ACCESS = "access"
REFRESH = "refresh"


# --------------------------------------------------------------------------- #
# Passwords
# --------------------------------------------------------------------------- #
def hash_password(password: str) -> str:
    if len(password.encode("utf-8")) > 72:
        raise ValueError("password_too_long")
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8")[:72], password_hash.encode("utf-8"))
    except (ValueError, TypeError):
        return False


def password_problems(password: str) -> list[str]:
    problems: list[str] = []
    if len(password) < settings.password_min_length:
        problems.append(f"Must be at least {settings.password_min_length} characters.")
    if not any(c.isupper() for c in password):
        problems.append("Must include an uppercase letter.")
    if not any(c.islower() for c in password):
        problems.append("Must include a lowercase letter.")
    if not any(c.isdigit() for c in password):
        problems.append("Must include a number.")
    return problems


# --------------------------------------------------------------------------- #
# JWT
# --------------------------------------------------------------------------- #
def _encode(payload: dict[str, Any]) -> str:
    return jwt.encode(
        payload,
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
        headers={"typ": "JWT"},
    )


def create_access_token(user_id: str, role: str, *, extra: dict | None = None) -> tuple[str, int]:
    now = datetime.now(timezone.utc)
    expires = now + timedelta(minutes=settings.access_token_ttl_minutes)
    payload = {
        "sub": user_id,
        "role": role,
        "type": ACCESS,
        "iss": settings.jwt_issuer,
        "aud": settings.app_name,
        "iat": int(now.timestamp()),
        "nbf": int(now.timestamp()),
        "exp": int(expires.timestamp()),
        "jti": secrets.token_hex(8),
    }
    if extra:
        payload.update(extra)
    return _encode(payload), int((expires - now).total_seconds())


def decode_token(token: str, *, expected_type: str) -> dict[str, Any]:
    """Raises jwt exceptions on failure; callers translate to HTTP responses."""
    payload = jwt.decode(
        token,
        settings.jwt_secret,
        algorithms=[settings.jwt_algorithm],
        audience=settings.app_name,
        issuer=settings.jwt_issuer,
        options={"require": ["exp", "iat", "sub", "type"]},
    )
    if payload.get("type") != expected_type:
        raise jwt.InvalidTokenError("unexpected_token_type")
    return payload


# --------------------------------------------------------------------------- #
# Opaque refresh tokens (stored hashed, rotated on every use)
# --------------------------------------------------------------------------- #
def new_opaque_token() -> tuple[str, str]:
    raw = secrets.token_urlsafe(48)
    return raw, hash_opaque(raw)


def hash_opaque(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a, b)


def sign_payload(body: bytes, secret: str | None = None) -> str:
    key = (secret or settings.payment_webhook_secret).encode("utf-8")
    return hmac.new(key, body, hashlib.sha256).hexdigest()


def verify_signature(body: bytes, signature: str, secret: str | None = None) -> bool:
    expected = sign_payload(body, secret)
    return hmac.compare_digest(expected, (signature or "").strip())


# --------------------------------------------------------------------------- #
# Booking references
# --------------------------------------------------------------------------- #
_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def booking_reference() -> str:
    return "TLW-" + "".join(secrets.choice(_ALPHABET) for _ in range(6))
