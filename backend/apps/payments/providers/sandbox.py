"""A test payment provider that behaves like a hosted checkout.

``create_checkout`` returns a link to the sandbox payment page in the web app.
That page lets a tester approve or decline the payment, which makes the sandbox
send a signed webhook to ``/api/v1/payments/webhooks/sandbox/`` the same way a
real gateway would. Refunds are confirmed by a signed webhook too. It is turned
off in production (``PAYMENT_SANDBOX_ENABLED``).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING, Any

from django.conf import settings

from . import CheckoutSession, InvalidWebhook, RefundResult, WebhookEvent

if TYPE_CHECKING:
    from apps.payments.models import OnlinePayment, PaymentRefund

SIGNATURE_HEADER = "x-sandbox-signature"
TOLERANCE_SECONDS = 300


def sign(body: bytes, timestamp: int | None = None, secret: str | None = None) -> str:
    timestamp = int(time.time()) if timestamp is None else timestamp
    key = (secret or settings.PAYMENT_SANDBOX_WEBHOOK_SECRET).encode()
    digest = hmac.new(key, f"{timestamp}.".encode() + body, hashlib.sha256).hexdigest()
    return f"t={timestamp},v1={digest}"


def build_event(event_type: str, data: dict[str, Any]) -> bytes:
    event = {"id": f"evt_{secrets.token_hex(12)}", "type": event_type, "data": data}
    return json.dumps(event, separators=(",", ":")).encode()


class SandboxProvider:
    code = "sandbox"

    def create_checkout(self, payment: OnlinePayment) -> CheckoutSession:
        reference = f"sbx_{secrets.token_urlsafe(18)}"
        return CheckoutSession(
            reference=reference,
            redirect_url=f"{settings.FRONTEND_URL}/sandbox-pay/{reference}",
        )

    def parse_webhook(self, headers: dict[str, str], body: bytes) -> WebhookEvent:
        header = headers.get(SIGNATURE_HEADER, "")
        parts = dict(p.split("=", 1) for p in header.split(",") if "=" in p)
        try:
            timestamp = int(parts.get("t", ""))
        except ValueError as exc:
            raise InvalidWebhook("Missing or malformed signature.") from exc
        if abs(time.time() - timestamp) > TOLERANCE_SECONDS:
            raise InvalidWebhook("The webhook timestamp is too old.")
        expected = sign(body, timestamp).split("v1=", 1)[1]
        if not hmac.compare_digest(expected, parts.get("v1", "")):
            raise InvalidWebhook("The webhook signature does not match.")
        try:
            event = json.loads(body)
            data = event["data"]
            amount = Decimal(str(data["amount"])) if "amount" in data else None
            return WebhookEvent(
                event_id=str(event["id"]),
                type=str(event["type"]),
                payment_reference=str(data.get("payment_reference", "")),
                refund_id=str(data.get("refund_id", "")),
                refund_reference=str(data.get("refund_reference", "")),
                amount=amount,
                currency=str(data.get("currency", "")),
                reason=str(data.get("reason", ""))[:200],
                raw=event,
            )
        except (KeyError, TypeError, ValueError, InvalidOperation) as exc:
            raise InvalidWebhook("The webhook body is not a valid event.") from exc

    def refund(self, refund: PaymentRefund) -> RefundResult:
        reference = f"sbxr_{secrets.token_urlsafe(12)}"
        body = build_event(
            "refund.succeeded",
            {
                "payment_reference": refund.payment.provider_reference,
                "refund_id": str(refund.pk),
                "refund_reference": reference,
                "amount": str(refund.amount),
                "currency": refund.payment.currency,
            },
        )
        # A real gateway calls the webhook later; the sandbox calls it straight away.
        from apps.payments.services import handle_webhook

        handle_webhook(self.code, {SIGNATURE_HEADER: sign(body)}, body)
        return RefundResult(reference=reference, status="pending")
