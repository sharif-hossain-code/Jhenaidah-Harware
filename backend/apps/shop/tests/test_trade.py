"""Returning trade buyers: "buy again" from the account's own paid orders, and quick
order by SKU or barcode. Both price on the server for the signed-in customer and never
add to the cart themselves."""

from decimal import Decimal as D

import pytest

from apps.catalog.models import Barcode, Product
from apps.customers.models import Customer
from apps.shop.models import OnlineOrder, OrderStatus

from .helpers import add, checkout

pytestmark = pytest.mark.django_db

BUY_AGAIN = "/api/v1/shop/buy-again/"
CHECK = "/api/v1/shop/quick-order/check/"


def place(client, lines, pickup, *, paid=True):
    add(client, *lines)
    total = client.get(f"/api/v1/shop/cart/?method=pickup&warehouse={pickup.pk}").json()["total"]
    r = checkout(client, total, pickup=pickup)
    assert r.status_code == 201, r.content
    number = r.json()["order"]["number"]
    if paid:
        OnlineOrder.objects.filter(number=number).update(status=OrderStatus.CONFIRMED)
    return number


@pytest.fixture
def stocked(materials, stock_in, warehouse_a):
    for name in ("cement", "tile", "paint"):
        stock_in(materials[name], warehouse_a, "50")
    return materials


def test_buy_again_needs_a_signed_in_account(store, shopper):
    r = shopper.get(BUY_AGAIN)
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "not_signed_in"


def test_buy_again_lists_only_this_accounts_paid_orders(
    store, shop_account, stocked, warehouse_a, units
):
    mine = shop_account("mine@example.com")
    place(mine, [(stocked["cement"], "2")], warehouse_a)
    place(mine, [(stocked["cement"], "3"), (stocked["tile"], "1", units["box"])], warehouse_a)
    place(mine, [(stocked["paint"], "1")], warehouse_a, paid=False)  # never paid
    other = shop_account("other@example.com")
    place(other, [(stocked["tile"], "4")], warehouse_a)

    body = mine.get(BUY_AGAIN).json()
    rows = [
        (r["sku"], r["unit_info"]["code"], r["quantity"], r["times_ordered"])
        for r in body["results"]
    ]
    # Newest order first; the cement's last quantity is 3 and it was ordered twice.
    assert rows == [("CEM-OPC-50", "bag", "3", 2), ("TILE-6060-BG", "box", "1", 1)]
    cement = body["results"][0]
    assert D(cement["unit_price"]) == D("18.50") and cement["stock"] == "in_stock"
    assert "cost" not in str(body) and "on_hand" not in str(body)
    # The other account sees only its own tile in m2, never mine.
    theirs = other.get(BUY_AGAIN).json()["results"]
    assert [(r["sku"], r["unit_info"]["code"]) for r in theirs] == [("TILE-6060-BG", "m2")]


def test_buy_again_uses_todays_business_price_and_drops_items_no_longer_online(
    store, shop_account, stocked, warehouse_a
):
    client = shop_account("trade@example.com")
    place(client, [(stocked["tile"], "2"), (stocked["paint"], "1")], warehouse_a)
    customer = Customer.objects.get(email="trade@example.com")
    customer.customer_type = "contractor"  # wholesale prices from now on
    customer.save()
    Product.objects.filter(pk=stocked["paint"].product_id).update(sell_online=False)

    results = client.get(BUY_AGAIN).json()["results"]
    assert [r["sku"] for r in results] == ["TILE-6060-BG"]
    assert D(results[0]["unit_price"]) == D("30.00")  # wholesale today, not the retail paid then


def test_quick_order_matches_sku_any_case_and_box_barcode(org, store, shopper, stocked, units):
    Barcode.objects.create(
        organization=org, variant=stocked["tile"], code="6291234500017", unit=units["box"]
    )
    r = shopper.post(
        CHECK,
        {
            "lines": [
                {"code": "cem-opc-50", "quantity": "4"},
                {"code": "6291234500017", "quantity": "٢"},  # Arabic digit two
                {"code": "TILE-6060-BG", "quantity": "1.5", "unit": "m2"},
            ]
        },
        format="json",
    )
    assert r.status_code == 200, r.content
    body = r.json()
    assert body["ok_count"] == 3
    cement, box, m2 = body["lines"]
    assert (cement["item"]["sku"], cement["item"]["quantity"]) == ("CEM-OPC-50", "4")
    assert D(cement["item"]["unit_price"]) == D("18.50")
    assert (box["item"]["unit_info"]["code"], box["item"]["quantity"]) == ("box", "2")
    assert D(box["item"]["unit_price"]) == D("35.00") * D("1.44")
    assert m2["item"]["unit_info"]["code"] == "m2" and m2["error"] == ""
    # Checking changes nothing in the cart.
    assert shopper.get("/api/v1/shop/cart/").json()["lines"] == []


def test_quick_order_reports_each_bad_line(org, store, shopper, stocked, materials, units):
    assert units["bag"].decimal_places == 0
    Product.objects.filter(pk=materials["pipe"].product_id).update(sell_online=False)
    lines = [
        {"code": "NOPE-1", "quantity": "1"},
        {"code": "PIPE-PVC-110", "quantity": "1"},
        {"code": "CEM-OPC-50", "quantity": "0"},
        {"code": "CEM-OPC-50", "quantity": "1.5"},
        {"code": "CEM-OPC-50", "quantity": "abc"},
        {"code": "CEM-OPC-50", "quantity": "1", "unit": "crate"},
        {"code": "CEM-OPC-50", "quantity": "60"},  # 50 in stock
        {"code": "", "quantity": "1"},
    ]
    body = shopper.post(CHECK, {"lines": lines}, format="json").json()
    errors = [ln["error"] for ln in body["lines"]]
    assert errors == [
        "unknown_code",
        "not_sold_online",
        "invalid_quantity",
        "invalid_quantity",
        "invalid_quantity",
        "invalid_unit",
        "",  # not enough stock is a warning, the cart flags it again
        "unknown_code",
    ]
    assert body["lines"][6]["item"]["problem"] == "insufficient_stock"
    assert body["lines"][6]["item"]["quantity"] == "60"  # never "6E+1"
    assert body["ok_count"] == 1
    # Nothing about the item that is not sold online.
    assert body["lines"][1]["item"] is None
    # The wrong unit still names the item and the units it comes in.
    assert [u["code"] for u in body["lines"][5]["item"]["units"]] == ["bag", "t"]


def test_quick_order_prices_for_the_signed_in_business_customer(store, shop_account, stocked):
    client = shop_account("trade@example.com")
    customer = Customer.objects.get(email="trade@example.com")
    customer.customer_type = "contractor"
    customer.save()
    body = client.post(
        CHECK, {"lines": [{"code": "TILE-6060-BG", "quantity": "2"}]}, format="json"
    ).json()
    assert body["signed_in"] is True
    assert D(body["lines"][0]["item"]["unit_price"]) == D("30.00")


def test_quick_order_rejects_bad_requests(store, shopper):
    assert shopper.post(CHECK, {"lines": []}, format="json").status_code == 400
    assert shopper.post(CHECK, {"lines": "CEM 1"}, format="json").status_code == 400
    assert shopper.post(CHECK, {"lines": ["CEM 1"]}, format="json").status_code == 400
    too_many = [{"code": "X", "quantity": "1"}] * 101
    r = shopper.post(CHECK, {"lines": too_many}, format="json")
    assert r.status_code == 400 and r.json()["error"]["code"] == "too_many_lines"
