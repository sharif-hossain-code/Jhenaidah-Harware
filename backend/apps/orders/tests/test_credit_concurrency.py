"""Credit checks are concurrency-safe: two confirmations for the same customer, on
separate database connections at the same moment, cannot both use the same headroom."""

from decimal import Decimal as D

import pytest

from apps.inventory.tests.test_concurrency import run_together
from apps.orders.credit import exposure
from apps.orders.models import SalesOrder

from .conftest import item

pytestmark = pytest.mark.django_db(transaction=True)


def test_parallel_confirmations_cannot_both_use_the_same_credit(
    books, stocked, contractor, salesperson, client_for, doc
):
    sales = client_for(salesperson)
    ids = []
    for _ in range(3):
        r = sales.post("/api/v1/sales-orders/", doc(contractor, [item(stocked["cement"], "30")]),
                       format="json")  # fmt: skip
        ids.append(r.json()["id"])  # 555.00 each; the limit is 1000.00

    def confirm(i: int) -> int:
        client = client_for(salesperson)
        return client.post(f"/api/v1/sales-orders/{ids[i]}/confirm/", {}).status_code

    results = run_together(3, confirm)
    assert sorted(results) == [200, 409, 409], results
    assert SalesOrder.objects.filter(status="confirmed").count() == 1
    assert exposure(contractor).exposure == D("555")
