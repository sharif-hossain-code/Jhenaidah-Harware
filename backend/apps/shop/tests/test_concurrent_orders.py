"""Section 12.2 scenarios 4, 6 and 7 for online orders, with real transactions on
several database connections: parallel orders cannot reserve more than is free, and
the same payment event delivered twice at once is applied once."""

from decimal import Decimal as D

import pytest
from rest_framework.test import APIClient

from apps.inventory.models import StockBalance
from apps.inventory.services import reconcile
from apps.inventory.tests.test_concurrency import run_together
from apps.payments.models import OnlinePayment, PaymentEvent
from apps.shop.models import OnlineOrder

from .helpers import add, checkout, success_event, webhook

pytestmark = pytest.mark.django_db(transaction=True)


def test_parallel_orders_never_reserve_more_than_is_free(
    org, store, materials, stock_in, warehouse_b
):
    cement = materials["cement"]
    stock_in(cement, warehouse_b, "5")
    clients = [APIClient() for _ in range(4)]
    for client in clients:
        add(client, (cement, "2"))  # 37.00 + 25.00 delivery

    results = run_together(4, lambda i: checkout(clients[i], "62.00").status_code)
    assert sorted(results) == [201, 201, 409, 409], results
    balance = StockBalance.objects.get(variant=cement, warehouse=warehouse_b)
    assert (balance.on_hand, balance.reserved) == (D("5"), D("4"))
    assert OnlineOrder.objects.count() == 2
    assert reconcile(org.id) == []


def test_the_same_event_delivered_twice_at_once_is_applied_once(
    store, materials, stock_in, warehouse_b
):
    cement = materials["cement"]
    stock_in(cement, warehouse_b, "5")
    client = APIClient()
    add(client, (cement, "1"))
    checkout(client, "43.50")
    body = success_event(OnlinePayment.objects.get())

    results = run_together(3, lambda i: webhook(APIClient(), body).json()["result"])
    assert sorted(results) == ["duplicate", "duplicate", "order_paid"], results
    assert PaymentEvent.objects.count() == 1
    order = OnlineOrder.objects.get()
    assert order.paid_total == D("43.50") and order.payment_status == "paid"
