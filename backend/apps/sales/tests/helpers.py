"""Request helpers for till tests."""

import uuid
from typing import Any

PASSWORD = "Str0ng-test-pass!"


def key() -> str:
    return uuid.uuid4().hex


def line(variant: Any, quantity: str = "1", **extra: Any) -> dict[str, Any]:
    return {"variant": str(variant.pk), "quantity": quantity, **extra}


def cash(amount: str, tendered: str | None = None) -> dict[str, Any]:
    return {"method": "cash", "amount": amount, "tendered": tendered or amount}


def checkout(client: Any, session: dict, lines: list, payments: list, **extra: Any) -> Any:
    body = {
        "session": session["id"],
        "idempotency_key": extra.pop("idempotency_key", key()),
        "lines": lines,
        "payments": payments,
        **extra,
    }
    return client.post("/api/v1/sales/checkout/", body, format="json")


def approval(
    client: Any, branch: Any, permission: str, username: str, password: str = PASSWORD
) -> Any:
    return client.post(
        "/api/v1/pos/approvals/",
        {
            "permission": permission,
            "branch": str(branch.pk),
            "username": username,
            "password": password,
        },
        format="json",
    )
