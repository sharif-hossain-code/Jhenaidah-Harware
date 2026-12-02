"""Payment provider abstraction.

A provider hosts the card form (so card data never touches this system), tells us
the result through signed webhooks, and refunds. Each provider implements
``PaymentProvider``; ``get_provider`` picks it by code. Only the sandbox exists
today; a real gateway is added as another module with the same three methods.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import TYPE_CHECKING, Any, Protocol

from django.conf import settings
from rest_framework import status
from rest_framework.exceptions import APIException

if TYPE_CHECKING:
    from apps.payments.models import OnlinePayment, PaymentRefund


class ProviderError(APIException):
    status_code = status.HTTP_502_BAD_GATEWAY
    default_code = "payment_provider_error"
    default_detail = "The payment provider could not be reached. Try again."


class InvalidWebhook(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "invalid_webhook"
    default_detail = "The webhook could not be verified."


@dataclass(frozen=True)
class CheckoutSession:
    reference: str
    redirect_url: str


@dataclass(frozen=True)
class WebhookEvent:
    """A verified provider event, in our own terms."""

    event_id: str
    type: str  # payment.succeeded, payment.failed, refund.succeeded, refund.failed
    payment_reference: str = ""
    refund_id: str = ""  # our PaymentRefund id, echoed back by the provider
    refund_reference: str = ""
    amount: Decimal | None = None
    currency: str = ""
    reason: str = ""
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class RefundResult:
    reference: str
    status: str  # "pending" (a webhook will confirm), "succeeded" or "failed"


class PaymentProvider(Protocol):
    code: str

    def create_checkout(self, payment: OnlinePayment) -> CheckoutSession: ...

    def parse_webhook(self, headers: dict[str, str], body: bytes) -> WebhookEvent: ...

    def refund(self, refund: PaymentRefund) -> RefundResult: ...


def get_provider(code: str | None = None) -> PaymentProvider:
    code = code or settings.PAYMENT_PROVIDER
    if code == "sandbox":
        if not settings.PAYMENT_SANDBOX_ENABLED:
            raise ProviderError("The sandbox payment provider is turned off.")
        from .sandbox import SandboxProvider

        return SandboxProvider()
    raise ProviderError(f"Unknown payment provider {code!r}.")
