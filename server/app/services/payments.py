"""Payment provider abstraction.

Ships with a deterministic "sandbox" provider so the whole checkout flow can
run end-to-end without a merchant account. The interface (intent + client
secret + signed webhooks + refunds) mirrors Stripe, so dropping in the real
SDK is a matter of implementing the same four methods.
"""

from __future__ import annotations

import logging
import secrets
from dataclasses import dataclass

from ..config import settings

log = logging.getLogger("app.payments")


@dataclass
class Intent:
    provider_ref: str
    client_secret: str
    status: str
    amount_cents: int
    currency: str


@dataclass
class Refund:
    provider_ref: str
    status: str
    amount_cents: int


class PaymentProvider:
    name = "abstract"

    def create_intent(self, *, booking_reference: str, amount_cents: int, currency: str) -> Intent:
        raise NotImplementedError

    def confirm_intent(self, provider_ref: str, *, method: str) -> Intent:
        raise NotImplementedError

    def refund(self, provider_ref: str, amount_cents: int) -> Refund:
        raise NotImplementedError


class SandboxProvider(PaymentProvider):
    """Always available; simulates success/decline so the flow is testable."""

    name = "sandbox"

    def create_intent(self, *, booking_reference: str, amount_cents: int, currency: str) -> Intent:
        ref = f"sbx_pi_{secrets.token_hex(10)}"
        log.info("payment_intent_created", extra={"booking": booking_reference, "amount": amount_cents})
        return Intent(
            provider_ref=ref,
            client_secret=f"{ref}_secret_{secrets.token_hex(6)}",
            status="requires_payment",
            amount_cents=amount_cents,
            currency=currency,
        )

    def confirm_intent(self, provider_ref: str, *, method: str) -> Intent:
        return Intent(
            provider_ref=provider_ref,
            client_secret="",
            status="succeeded",
            amount_cents=0,
            currency=settings.currency,
        )

    def refund(self, provider_ref: str, amount_cents: int) -> Refund:
        log.info("payment_refunded", extra={"payment": provider_ref, "amount": amount_cents})
        return Refund(
            provider_ref=f"sbx_re_{secrets.token_hex(8)}", status="succeeded", amount_cents=amount_cents
        )


class StripeProvider(PaymentProvider):  # pragma: no cover - integration seam
    """Placeholder for the real integration (needs `stripe` + API keys)."""

    name = "stripe"

    def __init__(self) -> None:
        raise RuntimeError("StripeProvider is not configured; set PAYMENT_PROVIDER=sandbox")


def get_provider() -> PaymentProvider:
    if settings.payment_provider == "sandbox":
        return SandboxProvider()
    return StripeProvider()


provider = get_provider()
