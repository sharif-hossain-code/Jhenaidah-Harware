"""Phase 10 performance guard: the busiest lists and reports run a fixed number of
database queries however many rows they return (no query per row). Each endpoint is
measured with a few rows, then again with five times as many.
Load timings are in docs/operations/PERFORMANCE.md."""

from decimal import Decimal as D

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.catalog.models import Product
from apps.inventory.models import ReorderRule
from apps.sales.tests import conftest as till_fixtures
from apps.sales.tests.helpers import cash, checkout, line
from apps.shop.models import StoreSettings
from conftest import make_item

pytestmark = pytest.mark.django_db

register_a = till_fixtures.register_a
till = till_fixtures.till

STAFF_LISTS = [
    "/api/v1/products/",
    "/api/v1/variants/",
    "/api/v1/stock-balances/",
    "/api/v1/stock-movements/",
    "/api/v1/sales/",
    "/api/v1/reports/inventory-valuation/",
    "/api/v1/reports/sales-summary/",
    "/api/v1/reports/product-profitability/",
    "/api/v1/reports/low-stock/",
    "/api/v1/dashboards/sales/",
    "/api/v1/dashboards/stock/",
]


def queries(client, path: str) -> int:
    with CaptureQueriesContext(connection) as ctx:
        r = client.get(path)
    assert r.status_code == 200, (path, r.content[:200])
    return len(ctx.captured_queries)


def test_lists_and_reports_do_not_query_per_row(
    org,
    owner,
    branch_a,
    warehouse_a,
    units,
    stock_in,
    client_for,
    register_a,
    till,
    make_user,
    role,
):
    cashier = make_user("cashier", (role("Cashier"), branch_a))
    StoreSettings.objects.create(
        organization=org, pricing_branch=branch_a, delivery_warehouse=warehouse_a
    )
    till_client, session = till(cashier, register_a)
    made = 0

    def grow(n: int) -> None:
        nonlocal made
        for _ in range(n):
            made += 1
            v = make_item(
                org,
                units,
                f"SKU-{made:03}",
                f"Item {made}",
                "pc",
                retail_price=D("10.0000"),
                standard_cost=D("6.0000"),
            )
            Product.objects.filter(pk=v.product_id).update(sell_online=True)
            stock_in(v, warehouse_a, "20", "6.00")
            ReorderRule.objects.create(
                organization=org,
                warehouse=warehouse_a,
                variant=v,
                min_quantity=D("50"),
                reorder_quantity=D("100"),
            )
            sold = checkout(
                till_client, session, [line(v, "2")], [cash("20.00")], expected_total="20.00"
            )
            assert sold.status_code == 201, sold.content

    staff, anonymous = client_for(owner), client_for(None)
    grow(2)
    small = {p: queries(staff, p) for p in STAFF_LISTS}
    small["shop"] = queries(anonymous, "/api/v1/shop/products/")
    grow(8)
    large = {p: queries(staff, p) for p in STAFF_LISTS}
    large["shop"] = queries(anonymous, "/api/v1/shop/products/")
    grown = {p: (small[p], large[p]) for p in small if large[p] > small[p]}
    assert grown == {}, f"queries grew with rows (few, many): {grown}"
