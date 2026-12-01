from decimal import Decimal
from typing import Any

import pytest
from rest_framework.test import APIClient

from apps.catalog.models import Product
from apps.shop.models import StoreSettings

SHOP_PASSWORD = "Shop-Passw0rd!"


@pytest.fixture
def store(org, branch_a, warehouse_a, warehouse_b, materials):
    """Prices from branch A; delivery from WH B, pickup at WH A. Every sample item is
    sold online."""
    Product.objects.filter(organization=org).update(sell_online=True)
    settings = StoreSettings.objects.create(
        organization=org,
        pricing_branch=branch_a,
        delivery_warehouse=warehouse_b,
        delivery_fee=Decimal("25.00"),
        free_delivery_over=Decimal("500.00"),
        payment_timeout_minutes=30,
    )
    settings.pickup_warehouses.set([warehouse_a])
    return settings


@pytest.fixture
def shopper() -> APIClient:
    return APIClient()


@pytest.fixture
def shop_account(client_for, store) -> Any:
    """``shop_account(email)`` registers an account and returns a signed-in client."""

    def _make(email: str = "buyer@example.com", name: str = "Mona Buyer") -> APIClient:
        client = APIClient()
        r = client.post(
            "/api/v1/shop/account/register/",
            {"name": name, "email": email, "password": SHOP_PASSWORD, "phone": "5551000"},
            format="json",
        )
        assert r.status_code == 201, r.content
        return client

    return _make
