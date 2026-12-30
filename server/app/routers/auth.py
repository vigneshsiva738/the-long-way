"""Registration, login, refresh-token rotation, profile."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Request, Response, status
from sqlalchemy import select

from ..config import settings
from ..deps import CurrentUser, DbSession
from ..errors import AuthError, ConflictError
from ..models import AuditLog, NewsletterSubscriber, RefreshToken, User
from ..ratelimit import limiter
from ..schemas import (
    LoginRequest, RefreshRequest, RegisterRequest, TokenPair, UpdateProfileRequest, UserOut,
)
from ..security import (
    REFRESH, create_access_token, hash_opaque, hash_password, new_opaque_token,
    password_problems, verify_password,
)
from ..services.notifications import email_service

log = logging.getLogger("app.auth")
router = APIRouter(prefix="/auth", tags=["auth"])


def _issue_tokens(db: DbSession, user: User, user_agent: str | None) -> TokenPair:
    access, expires_in = create_access_token(user.id, user.role)
    raw_refresh, hashed = new_opaque_token()
    db.add(RefreshToken(
        user_id=user.id,
        token_hash=hashed,
        expires_at=datetime.now(timezone.utc) + timedelta(days=settings.refresh_token_ttl_days),
        user_agent=(user_agent or "")[:255] or None,
    ))
    db.flush()
    return TokenPair(
        access_token=access,
        refresh_token=raw_refresh,
        expires_in=expires_in,
        user=UserOut.model_validate(user),
    )


def _normalise(email: str) -> str:
    return email.strip().lower()


@router.post("/register", response_model=TokenPair, status_code=status.HTTP_201_CREATED,
             summary="Create an account")
@limiter.limit(settings.rate_limit_auth)
def register(request: Request, response: Response, payload: RegisterRequest, db: DbSession) -> TokenPair:
    email = _normalise(payload.email)
    if db.execute(select(User).where(User.email == email)).scalar_one_or_none():
        raise ConflictError("An account with that email already exists.")

    problems = password_problems(payload.password)
    if problems:
        raise AuthError("Password is too weak.", code="weak_password", status_code=422, details=problems)

    user = User(
        email=email,
        password_hash=hash_password(payload.password),
        full_name=payload.full_name.strip(),
        phone=payload.phone,
        marketing_opt_in=payload.marketing_opt_in,
    )
    db.add(user)
    db.flush()

    if payload.marketing_opt_in:
        exists = db.execute(
            select(NewsletterSubscriber).where(NewsletterSubscriber.email == email)
        ).scalar_one_or_none()
        if not exists:
            db.add(NewsletterSubscriber(email=email, source="signup", confirmed=True))

    db.add(AuditLog(actor_id=user.id, action="user.registered", entity="user", entity_id=user.id, meta={}))
    tokens = _issue_tokens(db, user, request.headers.get("user-agent"))
    # Commit before the response: clients immediately use the new token.
    db.commit()
    email_service.welcome(user.email, user.full_name)
    log.info("user_registered", extra={"user_id": user.id})
    return tokens


@router.post("/login", response_model=TokenPair, summary="Exchange credentials for tokens")
@limiter.limit(settings.rate_limit_auth)
def login(request: Request, response: Response, payload: LoginRequest, db: DbSession) -> TokenPair:
    email = _normalise(payload.email)
    user = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    if user is None or not verify_password(payload.password, user.password_hash):
        # Same message for both cases: no account enumeration.
        raise AuthError("Email or password is incorrect.")
    if not user.is_active:
        raise AuthError("This account has been disabled.", code="account_disabled", status_code=403)

    user.last_login_at = datetime.now(timezone.utc)
    db.add(AuditLog(actor_id=user.id, action="user.login", entity="user", entity_id=user.id, meta={}))
    tokens = _issue_tokens(db, user, request.headers.get("user-agent"))
    db.commit()
    return tokens


@router.post("/refresh", response_model=TokenPair, summary="Rotate a refresh token")
@limiter.limit(settings.rate_limit_auth)
def refresh(request: Request, response: Response, payload: RefreshRequest, db: DbSession) -> TokenPair:
    hashed = hash_opaque(payload.refresh_token)
    stored = db.execute(select(RefreshToken).where(RefreshToken.token_hash == hashed)).scalar_one_or_none()
    if stored is None or stored.revoked_at is not None:
        raise AuthError("Refresh token is no longer valid. Please sign in again.")
    expires = stored.expires_at if stored.expires_at.tzinfo else stored.expires_at.replace(tzinfo=timezone.utc)
    if expires < datetime.now(timezone.utc):
        raise AuthError("Refresh token expired. Please sign in again.")

    user = db.get(User, stored.user_id)
    if user is None or not user.is_active:
        raise AuthError("Account not found or disabled.")

    # Rotation: the presented token is burned immediately (replay protection).
    stored.revoked_at = datetime.now(timezone.utc)
    tokens = _issue_tokens(db, user, request.headers.get("user-agent"))
    db.commit()
    return tokens


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, summary="Revoke a refresh token")
def logout(payload: RefreshRequest, db: DbSession) -> None:
    hashed = hash_opaque(payload.refresh_token)
    stored = db.execute(select(RefreshToken).where(RefreshToken.token_hash == hashed)).scalar_one_or_none()
    if stored and stored.revoked_at is None:
        stored.revoked_at = datetime.now(timezone.utc)
        db.commit()


@router.get("/me", response_model=UserOut, summary="Current user")
def me(user: CurrentUser) -> UserOut:
    return UserOut.model_validate(user)


@router.patch("/me", response_model=UserOut, summary="Update profile")
def update_me(payload: UpdateProfileRequest, user: CurrentUser, db: DbSession) -> UserOut:
    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()
    if payload.phone is not None:
        user.phone = payload.phone
    if payload.marketing_opt_in is not None:
        user.marketing_opt_in = payload.marketing_opt_in
    db.commit()
    return UserOut.model_validate(user)
