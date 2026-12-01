import secrets
from typing import Any

from apps.payments.models import OnlinePayment
from apps.payments.providers import sandbox


def key() -> str:
    return secrets.token_hex(12)


def add(client: Any, *lines: tuple[Any, str] | tuple[Any, str, Any]) -> Any:
    body = [
        {
            "variant": str(ln[0].pk),
            "quantity": ln[1],
            **({"unit": str(ln[2].pk)} if len(ln) > 2 else {}),
        }
        for ln in lines
    ]
    r = client.put("/api/v1/shop/cart/", {"lines": body}, format="json")
    assert r.status_code == 200, r.content
    return r.json()


def checkout(
    client: Any, total: str, *, pickup: Any = None, idem: str | None = None, **extra: Any
) -> Any:
    body = {
        "idempotency_key": idem or key(),
        "fulfilment_method": "pickup" if pickup else "delivery",
        "pickup_warehouse": str(pickup.pk) if pickup else None,
        "contact_name": "Mona Buyer",
        "contact_email": "buyer@example.com",
        "contact_phone": "5551000",
        "delivery_address": {"area": "Al Sadd", "street": "Street 820", "building": "12"},
        "expected_total": total,
        **extra,
    }
    return client.post("/api/v1/shop/checkout/", body, format="json")


def sandbox_pay(client: Any, checkout_url: str, outcome: str = "succeed") -> Any:
    reference = checkout_url.rstrip("/").rsplit("/", 1)[1]
    return client.post(
        f"/api/v1/payments/sandbox/{reference}/complete/", {"outcome": outcome}, format="json"
    )


def webhook(client: Any, body: bytes, signature: str | None = None) -> Any:
    return client.post(
        "/api/v1/payments/webhooks/sandbox/",
        body,
        content_type="application/json",
        HTTP_X_SANDBOX_SIGNATURE=signature if signature is not None else sandbox.sign(body),
    )


def success_event(payment: OnlinePayment) -> bytes:
    return sandbox.build_event(
        "payment.succeeded",
        {
            "payment_reference": payment.provider_reference,
            "amount": str(payment.amount),
            "currency": payment.currency,
        },
    )
