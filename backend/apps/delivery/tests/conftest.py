import datetime
from decimal import Decimal as D
from typing import Any

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from apps.delivery.models import Driver, Vehicle
from apps.shop.models import OnlineOrder
from apps.shop.tests.conftest import shopper, store  # noqa: F401 - shared fixtures
from apps.shop.tests.helpers import add, checkout, sandbox_pay

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64


@pytest.fixture(autouse=True)
def _private_media(settings, tmp_path):
    settings.PRIVATE_MEDIA_ROOT = str(tmp_path / "private")


@pytest.fixture
def cement(materials, stock_in, warehouse_b):
    """Cement at the delivery warehouse, 50 kg a bag, in two locations' worth of lots."""
    variant = materials["cement"]
    variant.weight_kg = D("50")
    variant.save(update_fields=["weight_kg"])
    stock_in(variant, warehouse_b, "40", "14.00")
    return variant


@pytest.fixture
def paid_order(shopper, store, django_capture_on_commit_callbacks):  # noqa: F811
    """``paid_order(qty)``: a paid delivery order for ``qty`` bags of cement."""

    def _make(variant: Any, qty: str, total: str, **extra: Any) -> OnlineOrder:
        add(shopper, (variant, qty))
        with django_capture_on_commit_callbacks(execute=True):
            r = checkout(shopper, total, **extra)
        assert r.status_code == 201, r.content
        with django_capture_on_commit_callbacks(execute=True):
            assert sandbox_pay(shopper, r.json()["checkout_url"]).status_code == 200
        return OnlineOrder.objects.get(number=r.json()["order"]["number"])

    return _make


@pytest.fixture
def supervisor(make_user, role, warehouse_b):
    """Picks and dispatches at the delivery warehouse."""
    return make_user("wh.super", (role("Warehouse Supervisor"), warehouse_b))


@pytest.fixture
def driver_user(make_user, role, branch_b):
    return make_user("driver.one", (role("Delivery Staff"), branch_b), first_name="Rashid")


@pytest.fixture
def crew(org, branch_b, driver_user):
    driver = Driver.objects.create(
        organization=org, branch=branch_b, name="Rashid", phone="5550001", user=driver_user
    )
    vehicle = Vehicle.objects.create(
        organization=org, branch=branch_b, plate_number="123456", capacity_kg=D("1500")
    )
    return driver, vehicle


@pytest.fixture
def tomorrow() -> str:
    return (timezone.localdate() + datetime.timedelta(days=1)).isoformat()


def signature(data: bytes = PNG, name: str = "signature.png") -> SimpleUploadedFile:
    return SimpleUploadedFile(name, data, content_type="image/png")
