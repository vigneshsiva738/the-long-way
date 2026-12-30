"""Shared dependencies: authentication, roles, pagination."""

from __future__ import annotations

from typing import Annotated

import jwt
from fastapi import Depends, Query, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .config import settings
from .database import get_db
from .errors import AuthError, ForbiddenError
from .models import User
from .security import ACCESS, decode_token

bearer = HTTPBearer(auto_error=False, description="JWT access token")

DbSession = Annotated[Session, Depends(get_db)]


def _unauthorized(message: str) -> AuthError:
    return AuthError(message, headers={"WWW-Authenticate": "Bearer"})


def get_current_user(
    request: Request,
    db: DbSession,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)] = None,
) -> User:
    if credentials is None or not credentials.credentials:
        raise _unauthorized("Missing bearer token.")
    try:
        payload = decode_token(credentials.credentials, expected_type=ACCESS)
    except jwt.ExpiredSignatureError:
        raise _unauthorized("Your session expired. Please sign in again.") from None
    except jwt.InvalidTokenError:
        raise _unauthorized("Invalid token.") from None

    user = db.get(User, payload.get("sub"))
    if user is None or not user.is_active:
        raise _unauthorized("Account not found or disabled.")
    request.state.user_id = user.id
    request.state.user_role = user.role
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def get_optional_user(
    request: Request,
    db: DbSession,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)] = None,
) -> User | None:
    if credentials is None or not credentials.credentials:
        return None
    try:
        payload = decode_token(credentials.credentials, expected_type=ACCESS)
    except jwt.PyJWTError:
        return None
    user = db.get(User, payload.get("sub"))
    return user if user and user.is_active else None


OptionalUser = Annotated[User | None, Depends(get_optional_user)]


def require_admin(user: CurrentUser) -> User:
    if not user.is_admin:
        raise ForbiddenError("Administrator access required.")
    return user


AdminUser = Annotated[User, Depends(require_admin)]


class Pagination:
    def __init__(
        self,
        page: int = Query(1, ge=1, le=1000),
        per_page: int = Query(12, ge=1, le=100),
    ) -> None:
        self.page = page
        self.per_page = per_page
        self.offset = (page - 1) * per_page

    @property
    def limit(self) -> int:
        return self.per_page


Paging = Annotated[Pagination, Depends()]


def idempotency_key(request: Request) -> str | None:
    raw = request.headers.get("Idempotency-Key")
    if raw is None:
        return None
    key = raw.strip()
    if not 8 <= len(key) <= 80:
        raise AuthError(
            "Idempotency-Key must be 8-80 characters.",
            status_code=status.HTTP_400_BAD_REQUEST,
            code="invalid_idempotency_key",
        )
    return key


IdempotencyKey = Annotated[str | None, Depends(idempotency_key)]


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


__all__ = [
    "AdminUser",
    "CurrentUser",
    "DbSession",
    "IdempotencyKey",
    "OptionalUser",
    "Pagination",
    "Paging",
    "client_ip",
    "settings",
]
