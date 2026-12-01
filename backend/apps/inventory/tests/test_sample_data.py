"""The development seed posts consistent stock and the ledger check agrees."""

from io import StringIO

import pytest
from django.core.management import call_command
from django.test import override_settings

from apps.inventory.models import StockBalance, StockMovement
from apps.purchasing.models import OrderStatus, PurchaseOrder

pytestmark = pytest.mark.django_db


@override_settings(DEBUG=True)
def test_seed_dev_data_posts_opening_stock_once():
    call_command("seed_dev_data", password="Dev-Passw0rd-123!", stdout=StringIO())
    call_command("seed_dev_data", password="Dev-Passw0rd-123!", stdout=StringIO())
    assert StockMovement.objects.filter(movement_type="opening").count() == 9
    assert StockBalance.objects.filter(warehouse__code="WH-CEN").exists()
    assert PurchaseOrder.objects.get().status == OrderStatus.APPROVED
    out = StringIO()
    call_command("check_stock_ledger", stdout=out)
    assert "agree" in out.getvalue()


def test_ledger_check_fails_on_a_difference(org, materials, warehouse_a, stock_in):
    stock_in(materials["cement"], warehouse_a, "10", "15")
    StockBalance.objects.update(on_hand=9)
    with pytest.raises(Exception, match="difference"):
        call_command("check_stock_ledger", stdout=StringIO())
