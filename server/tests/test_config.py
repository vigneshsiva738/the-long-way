"""Production refuses to start with development defaults; development stays easy."""

from app.config import DEFAULT_ADMIN_PASSWORD, Settings

STRONG_SECRET = "x" * 40


def test_development_accepts_defaults():
    assert Settings(environment="development").production_problems() == []


def test_production_with_safe_values_is_fine():
    cfg = Settings(
        environment="production",
        jwt_secret=STRONG_SECRET,
        admin_password="Sturdy-Pass-2027",
        payment_webhook_secret="whsec_live_9f2c",
    )
    assert cfg.production_problems() == []


def test_production_rejects_every_default_and_reports_them_together():
    cfg = Settings(
        environment="production",
        jwt_secret="dev-insecure-change-me-in-production",
        admin_password=DEFAULT_ADMIN_PASSWORD,
        payment_webhook_secret="whsec_dev_sandbox",
    )
    problems = cfg.production_problems()
    assert len(problems) == 3
    assert any("JWT_SECRET" in p for p in problems)
    assert any("ADMIN_PASSWORD" in p for p in problems)
    assert any("PAYMENT_WEBHOOK_SECRET" in p for p in problems)


def test_short_jwt_secret_is_rejected_in_production():
    cfg = Settings(
        environment="production",
        jwt_secret="short-but-not-dev",
        admin_password="Sturdy-Pass-2027",
        payment_webhook_secret="whsec_live_9f2c",
    )
    assert any("at least 32 bytes" in p for p in cfg.production_problems())


def test_validate_raises_with_a_clear_message():
    import pytest

    cfg = Settings(environment="production")
    with pytest.raises(RuntimeError, match="Refusing to start in production"):
        cfg.validate_for_production()
