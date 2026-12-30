"""Runtime configuration.

Everything is driven by environment variables so the same image runs in
local dev, staging and production. Defaults are dev-safe only.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent  # <repo>/server
PROJECT_ROOT = BASE_DIR.parent  # <repo>
CLIENT_DIR = Path(os.getenv("CLIENT_DIR", PROJECT_ROOT / "client"))
DATA_DIR = Path(os.getenv("DATA_DIR", BASE_DIR / "data"))


MIN_JWT_SECRET_BYTES = 32
DEFAULT_ADMIN_PASSWORD = "ChangeMe2027!"
DEFAULT_WEBHOOK_SECRETS = frozenset({"whsec_dev_sandbox", "whsec_change_me"})


def _bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


def _list(name: str, default: list[str]) -> list[str]:
    raw = os.getenv(name)
    if not raw:
        return default
    return [item.strip() for item in raw.split(",") if item.strip()]


@dataclass(frozen=True)
class Settings:
    app_name: str = "The Long Way API"
    environment: str = os.getenv("ENVIRONMENT", "development")
    api_prefix: str = "/api/v1"
    debug: bool = _bool("DEBUG", True)

    # Persistence -----------------------------------------------------------
    database_url: str = os.getenv("DATABASE_URL", f"sqlite:///{DATA_DIR / 'travel.db'}")
    sql_echo: bool = _bool("SQL_ECHO", False)

    # Auth ------------------------------------------------------------------
    jwt_secret: str = os.getenv("JWT_SECRET", "dev-insecure-change-me-in-production")
    jwt_algorithm: str = "HS256"
    jwt_issuer: str = "thelongway.api"
    access_token_ttl_minutes: int = _int("ACCESS_TOKEN_TTL_MINUTES", 30)
    refresh_token_ttl_days: int = _int("REFRESH_TOKEN_TTL_DAYS", 30)
    password_min_length: int = _int("PASSWORD_MIN_LENGTH", 10)

    # Commerce --------------------------------------------------------------
    currency: str = os.getenv("CURRENCY", "USD")
    tax_rate_bps: int = _int("TAX_RATE_BPS", 800)  # 8.00 %
    deposit_rate_bps: int = _int("DEPOSIT_RATE_BPS", 2000)  # 20.00 % deposit option
    booking_hold_minutes: int = _int("BOOKING_HOLD_MINUTES", 30)
    payment_provider: str = os.getenv("PAYMENT_PROVIDER", "sandbox")
    payment_webhook_secret: str = os.getenv("PAYMENT_WEBHOOK_SECRET", "whsec_dev_sandbox")

    # Cancellation policy (days before departure -> refund bps) -------------
    refund_tiers: tuple[tuple[int, int], ...] = ((60, 10000), (30, 5000), (0, 0))

    # Ops -------------------------------------------------------------------
    cors_origins: list[str] = field(
        default_factory=lambda: _list(
            "CORS_ORIGINS",
            [
                "http://localhost:8001",
                "http://127.0.0.1:8001",
                "http://localhost:5500",
                "http://127.0.0.1:5500",
            ],
        )
    )
    rate_limit_auth: str = os.getenv("RATE_LIMIT_AUTH", "20/minute")
    rate_limit_write: str = os.getenv("RATE_LIMIT_WRITE", "60/minute")
    rate_limit_public: str = os.getenv("RATE_LIMIT_PUBLIC", "240/minute")
    admin_email: str = os.getenv("ADMIN_EMAIL", "ops@thelongway.co")
    admin_password: str = os.getenv("ADMIN_PASSWORD", "ChangeMe2027!")
    seed_on_startup: bool = _bool("SEED_ON_STARTUP", True)
    serve_frontend: bool = _bool("SERVE_FRONTEND", True)
    client_dir: str = str(CLIENT_DIR)
    log_level: str = os.getenv("LOG_LEVEL", "INFO")

    @property
    def is_production(self) -> bool:
        return self.environment.lower() in {"production", "prod"}

    def production_problems(self) -> list[str]:
        """Everything that must be fixed before this configuration may serve traffic."""
        if not self.is_production:
            return []
        problems: list[str] = []
        if self.jwt_secret.startswith("dev-") or len(self.jwt_secret.encode("utf-8")) < MIN_JWT_SECRET_BYTES:
            problems.append(
                f"JWT_SECRET must be at least {MIN_JWT_SECRET_BYTES} bytes and not a development value"
            )
        if self.admin_password == DEFAULT_ADMIN_PASSWORD:
            problems.append("ADMIN_PASSWORD must be changed from the development default")
        if self.payment_webhook_secret in DEFAULT_WEBHOOK_SECRETS:
            problems.append("PAYMENT_WEBHOOK_SECRET must be changed from the development default")
        return problems

    def validate_for_production(self) -> None:
        problems = self.production_problems()
        if problems:
            raise RuntimeError("Refusing to start in production: " + "; ".join(problems))


settings = Settings()
DATA_DIR.mkdir(parents=True, exist_ok=True)
