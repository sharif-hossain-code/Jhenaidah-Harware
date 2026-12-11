"""Recommended products: bought together (paid online orders and till sales), then
similar products (same category, sibling category, same brand). Only products sold
online are shown, with public prices and stock labels; nothing about other shoppers."""

import pytest

from apps.catalog.models import Brand, Category, Product
from apps.sales.models import Sale, SaleLine, SaleStatus
from apps.shop.models import OnlineOrder, OrderStatus

from .helpers import add, checkout

pytestmark = pytest.mark.django_db


def recs(client, product):
    product.refresh_from_db()
    r = client.get(f"/api/v1/shop/products/{product.slug}/recommendations/")
    assert r.status_code == 200, r.content
    body = r.json()
    return [c["slug"] for c in body["bought_together"]], [c["slug"] for c in body["similar"]]


def order(client, lines, pickup, *, paid=True):
    add(client, *lines)
    total = client.get(f"/api/v1/shop/cart/?method=pickup&warehouse={pickup.pk}").json()["total"]
    r = checkout(client, total, pickup=pickup)
    assert r.status_code == 201, r.content
    if paid:
        OnlineOrder.objects.filter(number=r.json()["order"]["number"]).update(
            status=OrderStatus.CONFIRMED
        )


@pytest.fixture
def shelves(org, store, materials, stock_in, warehouse_a):
    building = Category.objects.create(organization=org, name="Building", slug="building")
    masonry = Category.objects.create(
        organization=org, name="Masonry", slug="masonry", parent=building
    )
    tiles = Category.objects.create(organization=org, name="Tiles", slug="tiles", parent=building)
    finishes = Category.objects.create(organization=org, name="Finishes", slug="finishes")
    acme = Brand.objects.create(organization=org, name="Acme")
    placement = {
        "cement": (masonry, acme),
        "sand": (masonry, None),
        "tile": (tiles, None),
        "paint": (finishes, None),
        "pipe": (None, acme),
        "screw": (finishes, None),
    }
    for name, (category, brand) in placement.items():
        Product.objects.filter(variants=materials[name]).update(category=category, brand=brand)
        stock_in(materials[name], warehouse_a, "50")
    return {k: Product.objects.get(variants=v) for k, v in materials.items()}


def test_similar_products_follow_category_then_siblings_then_brand(shopper, shelves):
    together, similar = recs(shopper, shelves["cement"])
    assert together == []  # nothing sold yet
    # Same category (sand), then the sibling category (tile), then the same brand (pipe).
    assert similar[:3] == [shelves["sand"].slug, shelves["tile"].slug, shelves["pipe"].slug]
    assert shelves["cement"].slug not in similar
    assert shelves["paint"].slug not in similar  # unrelated


def test_bought_together_counts_paid_baskets_online_and_at_the_till(
    shopper, shop_account, shelves, materials, warehouse_a, branch_a, org, units
):
    buyer = shop_account("buyer@example.com")
    order(buyer, [(materials["cement"], "2"), (materials["paint"], "1")], warehouse_a)
    order(buyer, [(materials["cement"], "1"), (materials["screw"], "10")], warehouse_a)
    # An unpaid order does not count.
    order(buyer, [(materials["cement"], "1"), (materials["pipe"], "1")], warehouse_a, paid=False)
    # A completed till sale counts; a voided one does not.
    for status in (SaleStatus.COMPLETED, SaleStatus.VOIDED):
        sale = Sale.objects.create(
            organization=org,
            branch=branch_a,
            warehouse=warehouse_a,
            status=status,
            number=f"INV-T-{status}",
            price_type="retail",
            currency="QAR",
        )
        for n, name in enumerate(("cement", "paint"), start=1):
            SaleLine.objects.create(
                sale=sale,
                line_no=n,
                variant=materials[name],
                unit=Product.objects.get(variants=materials[name]).base_unit,
                quantity=1,
                factor=1,
                base_quantity=1,
                resolved_unit_price=1,
                unit_price=1,
                line_total=1,
            )

    together, similar = recs(shopper, shelves["cement"])
    # Paint is in two paid baskets, screws in one; the unpaid pipe is left out.
    assert together == [shelves["paint"].slug, shelves["screw"].slug]
    assert not set(together) & set(similar)  # never listed twice

    # A product no longer sold online is never recommended.
    Product.objects.filter(pk=shelves["paint"].pk).update(sell_online=False)
    together, _ = recs(shopper, shelves["cement"])
    assert together == [shelves["screw"].slug]


def test_cards_show_public_prices_only_and_cart_recommendations(shopper, shelves):
    body = shopper.get(f"/api/v1/shop/products/{shelves['cement'].slug}/recommendations/").json()
    card = body["similar"][0]
    assert {"slug", "name", "price", "stock", "unit"} <= card.keys()
    assert "cost" not in str(card) and "available" not in card

    # For several products (the cart), none of them is recommended back.
    slugs = f"{shelves['cement'].slug},{shelves['sand'].slug}"
    body = shopper.get(f"/api/v1/shop/recommendations/?products={slugs}").json()
    listed = [c["slug"] for c in body["bought_together"] + body["similar"]]
    assert shelves["tile"].slug in listed
    assert shelves["cement"].slug not in listed and shelves["sand"].slug not in listed
    assert shopper.get("/api/v1/shop/recommendations/").json() == {
        "bought_together": [],
        "similar": [],
    }


def test_unknown_or_offline_product_is_not_found(shopper, shelves):
    assert shopper.get("/api/v1/shop/products/no-such-thing/recommendations/").status_code == 404
    Product.objects.filter(pk=shelves["sand"].pk).update(sell_online=False)
    url = f"/api/v1/shop/products/{shelves['sand'].slug}/recommendations/"
    assert shopper.get(url).status_code == 404
