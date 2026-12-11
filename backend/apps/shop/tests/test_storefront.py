"""Phase 5: the public catalogue, shop accounts and the cart. The storefront never
trusts browser prices and never shows costs, exact stock or other customers' prices."""

from decimal import Decimal as D

import pytest

from apps.catalog.models import Brand, Category, Product, Tracking
from apps.customers.models import Customer

from .conftest import SHOP_PASSWORD
from .helpers import add

pytestmark = pytest.mark.django_db


def test_catalogue_shows_retail_prices_and_stock_labels_only(
    store, shopper, materials, stock_in, warehouse_a, warehouse_b
):
    stock_in(materials["cement"], warehouse_a, "40", "14.00")
    stock_in(materials["tile"], warehouse_b, "2", "22.50")
    Product.objects.filter(pk=materials["pipe"].product_id).update(sell_online=False)
    screw = materials["screw"].product
    screw.tracking = Tracking.SERIAL
    screw.save()

    r = shopper.get("/api/v1/shop/products/")
    assert r.status_code == 200, r.content
    cards = {c["name"]: c for c in r.json()["results"]}
    assert "PVC pipe 110 mm" not in cards  # not sold online
    assert "Wood screw 4x40" not in cards  # serial items are not sold online yet
    cement = cards["Portland cement 50 kg"]
    assert cement["price"] == "18.5000" and cement["unit"]["code"] == "bag"
    assert cement["stock"] == "in_stock"
    assert cards["Washed sand"]["stock"] == "out_of_stock"
    text = r.content.decode()
    for secret in ("cost", "on_hand", "reserved", "14.00", "wholesale"):
        assert secret not in text

    detail = shopper.get(f"/api/v1/shop/products/{cement['slug']}/").json()
    assert {u["code"]: u["price"] for u in detail["variants"][0]["units"]} == {
        "bag": "18.5000",
        "t": "370.0000",
    }
    tile = shopper.get(f"/api/v1/shop/products/{cards['Floor tile 60x60 Beige']['slug']}/").json()
    assert {u["code"]: u["price"] for u in tile["variants"][0]["units"]}["box"] == "50.4000"
    assert shopper.get("/api/v1/shop/products/pvc-pipe-110-mm/").status_code == 404


def test_search_filter_and_sort(store, shopper, materials):
    r = shopper.get("/api/v1/shop/products/", {"q": "CEM-OPC-50"}).json()
    assert [c["name"] for c in r["results"]] == ["Portland cement 50 kg"]
    by_price = shopper.get("/api/v1/shop/products/", {"sort": "price_desc"}).json()["results"]
    prices = [D(c["price"]) for c in by_price]
    assert prices == sorted(prices, reverse=True)
    assert shopper.get("/api/v1/shop/products/", {"category": "nope"}).status_code == 404


def _names(client, **params):
    return [c["name"] for c in client.get("/api/v1/shop/products/", params).json()["results"]]


def test_search_matches_each_word_in_any_order(store, shopper, materials):
    assert _names(shopper, q="cement portland") == ["Portland cement 50 kg"]
    assert _names(shopper, q="PORTLAND 50") == ["Portland cement 50 kg"]
    # Every word must match somewhere.
    assert _names(shopper, q="portland sand") == []


def test_search_corrects_a_typo_and_says_so(store, shopper, materials):
    r = shopper.get("/api/v1/shop/products/", {"q": "cemnt"}).json()
    assert r["corrected_query"] == "cement"
    assert [c["name"] for c in r["results"]] == ["Portland cement 50 kg"]
    # A query that already matches is left alone.
    assert shopper.get("/api/v1/shop/products/", {"q": "cement"}).json()["corrected_query"] is None
    # Nothing close: no correction and no results.
    r = shopper.get("/api/v1/shop/products/", {"q": "xylophone"}).json()
    assert r["corrected_query"] is None and r["results"] == []


def test_relevance_puts_name_starts_first(store, shopper, materials):
    names = _names(shopper, q="w")
    assert names.index("Washed sand") < names.index("Emulsion paint white")


def test_filter_by_several_brands_and_price_range(org, store, shopper, materials):
    a = Brand.objects.create(organization=org, name="Alpha")
    b = Brand.objects.create(organization=org, name="Beta")
    Product.objects.filter(pk=materials["cement"].product_id).update(brand=a)
    Product.objects.filter(pk=materials["paint"].product_id).update(brand=b)
    Product.objects.filter(pk=materials["cable"].product_id).update(brand=b)

    r = shopper.get("/api/v1/shop/products/").json()
    assert {f["name"]: f["count"] for f in r["facets"]["brands"]} == {"Alpha": 1, "Beta": 2}
    assert D(r["facets"]["price"]["min"]) <= D("0.15") and D(r["facets"]["price"]["max"]) >= D("35")

    assert sorted(_names(shopper, brand="Alpha|Beta")) == [
        "Cable 2.5 mm² red",
        "Emulsion paint white",
        "Portland cement 50 kg",
    ]
    assert _names(shopper, brand="Beta", min_price="10", max_price="20") == ["Emulsion paint white"]
    priced = _names(shopper, min_price="3", max_price="3.5")
    assert priced == ["Steel rebar 12 mm x 12 m"]
    # Nonsense bounds are ignored rather than failing.
    assert len(_names(shopper, min_price="abc", max_price="-5")) == len(_names(shopper))


def test_search_reports_categories_with_counts(org, store, shopper, materials):
    binders = Category.objects.create(
        organization=org, name="Binders", name_ar="مواد ربط", slug="binders"
    )
    Product.objects.filter(pk=materials["cement"].product_id).update(category=binders)
    r = shopper.get("/api/v1/shop/products/", {"q": "cement"}).json()
    assert r["facets"]["categories"] == [
        {"slug": "binders", "name": "Binders", "name_ar": "مواد ربط", "count": 1}
    ]


def test_closed_store_and_no_settings(org, shopper):
    r = shopper.get("/api/v1/shop/products/")
    assert r.status_code == 503 and r.json()["error"]["code"] == "store_closed"


def test_register_sign_in_and_out(store, shop_account, shopper):
    client = shop_account("mona@example.com")
    me = client.get("/api/v1/shop/account/").json()
    assert me["email"] == "mona@example.com" and me["business_pricing"] is False
    assert Customer.objects.get(email="mona@example.com").code.startswith("WC-")

    dup = shopper.post(
        "/api/v1/shop/account/register/",
        {"name": "X", "email": "MONA@example.com", "password": SHOP_PASSWORD},
        format="json",
    )
    assert dup.status_code == 400
    weak = shopper.post(
        "/api/v1/shop/account/register/",
        {"name": "X", "email": "x@example.com", "password": "123"},
        format="json",
    )
    assert weak.status_code == 400 and "password" in weak.json()["error"]["details"]

    wrong = shopper.post(
        "/api/v1/shop/account/login/",
        {"email": "mona@example.com", "password": "nope-nope"},
        format="json",
    )
    assert wrong.status_code == 403
    ok = shopper.post(
        "/api/v1/shop/account/login/",
        {"email": "Mona@Example.com", "password": SHOP_PASSWORD},
        format="json",
    )
    assert ok.status_code == 200
    assert shopper.post("/api/v1/shop/account/logout/").status_code == 204
    assert shopper.get("/api/v1/shop/account/").status_code == 204


def test_a_shop_account_cannot_use_staff_endpoints(store, shop_account):
    client = shop_account()
    for path in (
        "/api/v1/sales/",
        "/api/v1/customers/",
        "/api/v1/online-orders/",
        "/api/v1/auth/me/",
    ):
        assert client.get(path).status_code in (401, 403), path


def test_cart_is_priced_on_the_server(store, shopper, materials, stock_in, warehouse_a, units):
    stock_in(materials["cement"], warehouse_a, "10")
    stock_in(materials["tile"], warehouse_a, "20")
    cart = shopper.put(
        "/api/v1/shop/cart/",
        {
            "lines": [
                {"variant": str(materials["cement"].pk), "quantity": "2", "unit_price": "0.01"},
                {
                    "variant": str(materials["tile"].pk),
                    "quantity": "1",
                    "unit": str(units["box"].pk),
                },
                {"variant": str(materials["cement"].pk), "quantity": "1"},
            ]
        },
        format="json",
    ).json()
    lines = {ln["sku"]: ln for ln in cart["lines"]}
    assert lines["CEM-OPC-50"]["quantity"] == "3" and lines["CEM-OPC-50"]["unit_price"] == "18.5000"
    assert lines["TILE-6060-BG"]["line_total"] == "50.40"
    assert cart["subtotal"] == "105.90" and cart["delivery_fee"] == "25.00"
    # Persisted on the server for this session.
    assert shopper.get("/api/v1/shop/cart/").json()["subtotal"] == "105.90"
    # The total checkout will charge depends on how the order is fulfilled.
    assert shopper.get("/api/v1/shop/cart/").json()["total"] is None
    # Nothing is stocked at the delivery warehouse, so only the fee would be charged.
    delivery = shopper.get("/api/v1/shop/cart/?method=delivery").json()
    assert delivery["problems"] == ["insufficient_stock"] and delivery["total"] == "25.00"
    pickup = f"/api/v1/shop/cart/?method=pickup&warehouse={warehouse_a.pk}"
    assert shopper.get(pickup).json()["total"] == "105.90"

    too_many = add(shopper, (materials["cement"], "11"))
    assert too_many["lines"][0]["problem"] == "insufficient_stock"
    bad = shopper.put(
        "/api/v1/shop/cart/", {"lines": [{"variant": "x", "quantity": "-1"}]}, format="json"
    )
    assert bad.status_code == 400


def test_business_customer_sees_their_own_price_and_guest_cart_merges(
    org, store, shopper, shop_account, materials, stock_in, warehouse_a
):
    stock_in(materials["tile"], warehouse_a, "20")
    shop_account("trade@example.com")
    customer = Customer.objects.get(email="trade@example.com")
    customer.customer_type = "contractor"  # wholesale prices
    customer.save()

    add(shopper, (materials["tile"], "2"))
    assert shopper.get("/api/v1/shop/cart/").json()["subtotal"] == "70.00"  # retail as a guest
    shopper.post(
        "/api/v1/shop/account/login/",
        {"email": "trade@example.com", "password": SHOP_PASSWORD},
        format="json",
    )
    cart = shopper.get("/api/v1/shop/cart/").json()
    assert cart["lines"][0]["quantity"] == "2"  # the guest cart came along
    assert cart["subtotal"] == "60.00"  # wholesale 30.00
    assert shopper.get("/api/v1/shop/account/").json()["business_pricing"] is True
