"""Catalogue API: constraints, permissions, isolation, audit and search."""

from decimal import Decimal as D

import pytest
from django.db import IntegrityError, transaction

from apps.access.models import Role
from apps.audit.models import AuditEvent
from apps.catalog.models import (
    Barcode,
    Category,
    Product,
    ProductVariant,
    UnitConversion,
    UnitOfMeasure,
)
from conftest import make_item

pytestmark = pytest.mark.django_db


@pytest.fixture
def cashier(org, make_user, branch_a):
    role = Role.objects.get(organization=org, name="Cashier")
    return make_user("cashier", (role, branch_a))


@pytest.fixture
def catalog_admin(make_user, make_role):
    role = make_role(
        "products.view", "products.create", "products.update", "products.archive",
        "catalog.manage", name="Catalogue admin",
    )  # fmt: skip
    return make_user("catalog.admin", (role, None))


def new_product(units, sku="NEW-1", **extra):
    return {
        "name": "Gypsum board 12.5 mm",
        "base_unit": str(units["pc"].id),
        "variants": [{"sku": sku, "retail_price": "24.5000", **extra}],
    }


# --- SKU and barcode constraints ----------------------------------------------


def test_sku_is_unique_per_organization_ignoring_case(org, other_org, units, materials):
    product = materials["tile"].product
    with pytest.raises(IntegrityError), transaction.atomic():
        ProductVariant.objects.create(organization=org, product=product, sku="tile-6060-bg")
    # Another organization may use the same SKU.
    other_m2 = UnitOfMeasure.objects.get(organization=other_org, code="m2")
    other = Product.objects.create(organization=other_org, name="Tile", base_unit=other_m2)
    ProductVariant.objects.create(organization=other_org, product=other, sku="TILE-6060-BG")


def test_api_rejects_duplicate_sku(client_for, owner, units, materials):
    response = client_for(owner).post(
        "/api/v1/products/", new_product(units, sku="tile-6060-bg"), format="json"
    )
    assert response.status_code == 400
    assert "already in use" in str(response.json()["error"]["details"])


def test_barcode_is_unique_per_organization(client_for, owner, org, materials):
    Barcode.objects.create(organization=org, variant=materials["tile"], code="6291234567890")
    with pytest.raises(IntegrityError), transaction.atomic():
        Barcode.objects.create(organization=org, variant=materials["cement"], code="6291234567890")
    response = client_for(owner).post(
        "/api/v1/barcodes/",
        {"variant": str(materials["cement"].id), "code": "6291234567890"},
        format="json",
    )
    assert response.status_code == 400
    assert "already assigned" in str(response.json())


def test_pack_barcode_needs_a_conversion(client_for, owner, units, materials):
    client = client_for(owner)
    ok = client.post(
        "/api/v1/barcodes/",
        {"variant": str(materials["tile"].id), "code": "BOX-0001", "unit": str(units["box"].id)},
        format="json",
    )
    assert ok.status_code == 201
    bad = client.post(
        "/api/v1/barcodes/",
        {"variant": str(materials["tile"].id), "code": "ROLL-1", "unit": str(units["roll"].id)},
        format="json",
    )
    assert bad.status_code == 400


def test_lookup_by_barcode_and_sku(client_for, cashier, org, units, materials):
    Barcode.objects.create(
        organization=org, variant=materials["tile"], code="BOX-777", unit=units["box"]
    )
    client = client_for(cashier)
    by_barcode = client.get("/api/v1/variants/lookup/", {"code": "BOX-777"})
    assert by_barcode.status_code == 200
    assert by_barcode.json()["sku"] == "TILE-6060-BG"
    assert by_barcode.json()["scanned_unit"] == "box"
    by_sku = client.get("/api/v1/variants/lookup/", {"code": "cem-opc-50"})
    assert by_sku.json()["sku"] == "CEM-OPC-50"
    assert client.get("/api/v1/variants/lookup/", {"code": "nope"}).status_code == 404


# --- Products --------------------------------------------------------------------


def test_create_product_with_variant_and_barcode_is_audited(client_for, catalog_admin, units):
    response = client_for(catalog_admin).post(
        "/api/v1/products/",
        {
            "name": "Ceramic wall tile 30x60",
            "base_unit": str(units["m2"].id),
            "variants": [
                {"sku": "wt-3060-wh", "attributes": {"colour": "White"}, "barcode": "111"},
                {"sku": "WT-3060-GR", "attributes": {"colour": "Grey"}},
            ],
        },
        format="json",
    )
    assert response.status_code == 201, response.json()
    body = response.json()
    assert sorted(v["sku"] for v in body["variants"]) == ["WT-3060-GR", "WT-3060-WH"]
    white = next(v for v in body["variants"] if v["sku"] == "WT-3060-WH")
    assert white["barcodes"][0]["code"] == "111"
    assert white["display_name"] == "Ceramic wall tile 30x60 White"
    assert AuditEvent.objects.filter(action="product.created", entity_id=body["id"]).exists()


def test_product_needs_a_variant(client_for, owner, units):
    payload = {"name": "Empty", "base_unit": str(units["pc"].id), "variants": []}
    response = client_for(owner).post("/api/v1/products/", payload, format="json")
    assert response.status_code == 400


def test_cashier_can_read_but_not_write(client_for, cashier, units, materials):
    client = client_for(cashier)
    assert client.get("/api/v1/products/").status_code == 200
    assert client.post("/api/v1/products/", new_product(units), format="json").status_code == 403
    product = materials["tile"].product
    assert client.patch(f"/api/v1/products/{product.id}/", {"name": "x"}).status_code == 403
    assert client.post(f"/api/v1/products/{product.id}/archive/").status_code == 403
    assert client.post("/api/v1/categories/", {"name": "Tiles"}).status_code == 403


def test_branch_scoped_grant_cannot_write_catalogue(
    client_for, make_user, make_role, branch_a, units
):
    role = make_role("products.view", "products.create", name="Branch product creator")
    user = make_user("branch.creator", (role, branch_a))
    response = client_for(user).post("/api/v1/products/", new_product(units), format="json")
    assert response.status_code == 403


def test_costs_hidden_without_view_cost(client_for, cashier, owner, materials):
    tile = materials["tile"]
    hidden = client_for(cashier).get(f"/api/v1/variants/{tile.id}/").json()
    assert "standard_cost" not in hidden and "purchase_price" not in hidden
    assert hidden["retail_price"] == "35.0000"
    shown = client_for(owner).get(f"/api/v1/variants/{tile.id}/").json()
    assert shown["standard_cost"] == "22.5000"


def test_cost_cannot_be_written_without_view_cost(client_for, make_user, make_role, materials):
    role = make_role("products.view", "products.update", name="Price editor")
    user = make_user("editor", (role, None))
    tile = materials["tile"]
    response = client_for(user).patch(
        f"/api/v1/variants/{tile.id}/", {"standard_cost": "1.0000", "retail_price": "36"}
    )
    assert response.status_code == 200
    tile.refresh_from_db()
    assert tile.standard_cost == D("22.5000")
    assert tile.retail_price == D("36")


def test_archive_and_unarchive(client_for, catalog_admin, materials):
    client = client_for(catalog_admin)
    product = materials["sand"].product
    assert client.post(f"/api/v1/products/{product.id}/archive/").json()["is_active"] is False
    assert [
        p["name"] for p in client.get("/api/v1/products/?is_active=false").json()["results"]
    ] == ["Washed sand"]
    assert client.post(f"/api/v1/products/{product.id}/unarchive/").json()["is_active"] is True
    actions = list(AuditEvent.objects.values_list("action", flat=True))
    assert "product.archived" in actions and "product.unarchived" in actions


def test_base_unit_is_fixed_once_conversions_exist(client_for, owner, units, materials):
    product = materials["tile"].product
    response = client_for(owner).patch(
        f"/api/v1/products/{product.id}/", {"base_unit": str(units["pc"].id)}, format="json"
    )
    assert response.status_code == 400


def test_search_and_category_filter_include_subcategories(client_for, owner, org, materials):
    finishes = Category.objects.create(organization=org, name="Finishes", slug="finishes")
    tiles = Category.objects.create(organization=org, name="Tiles", slug="tiles", parent=finishes)
    Product.objects.filter(pk=materials["tile"].product_id).update(category=tiles)
    client = client_for(owner)
    by_category = client.get(f"/api/v1/products/?category={finishes.id}").json()["results"]
    assert [p["name"] for p in by_category] == ["Floor tile 60x60 Beige"]
    by_sku = client.get("/api/v1/products/?search=rb-12").json()["results"]
    assert [p["name"] for p in by_sku] == ["Steel rebar 12 mm x 12 m"]
    Barcode.objects.create(organization=org, variant=materials["pipe"], code="999000")
    by_barcode = client.get("/api/v1/products/?search=999000").json()["results"]
    assert [p["name"] for p in by_barcode] == ["PVC pipe 110 mm"]


def test_category_cannot_be_its_own_ancestor(client_for, owner, org):
    parent = Category.objects.create(organization=org, name="A", slug="a")
    child = Category.objects.create(organization=org, name="B", slug="b", parent=parent)
    response = client_for(owner).patch(
        f"/api/v1/categories/{parent.id}/", {"parent": str(child.id)}, format="json"
    )
    assert response.status_code == 400


def test_category_slug_generated_and_path_shown(client_for, owner, org):
    client = client_for(owner)
    parent = client.post("/api/v1/categories/", {"name": "Plumbing"}).json()
    child = client.post(
        "/api/v1/categories/", {"name": "PVC Pipes", "parent": parent["id"]}, format="json"
    ).json()
    assert child["slug"] == "pvc-pipes"
    assert child["path"] == "Plumbing / PVC Pipes"


# --- Conversions through the API -------------------------------------------------


def test_conversion_factor_cannot_be_edited(client_for, owner, materials):
    conversion = UnitConversion.objects.get(product=materials["tile"].product)
    response = client_for(owner).patch(
        f"/api/v1/unit-conversions/{conversion.id}/", {"factor": "1.08"}, format="json"
    )
    assert response.status_code == 400
    conversion.refresh_from_db()
    assert conversion.factor == D("1.44")


def test_conversion_replaced_by_deactivating_then_adding(client_for, owner, units, materials):
    client = client_for(owner)
    product = materials["tile"].product
    old = UnitConversion.objects.get(product=product)
    payload = {"product": str(product.id), "unit": str(units["box"].id), "factor": "1.08"}
    assert client.post("/api/v1/unit-conversions/", payload, format="json").status_code == 400
    deactivate = client.patch(f"/api/v1/unit-conversions/{old.id}/", {"is_active": False})
    assert deactivate.status_code == 200
    created = client.post("/api/v1/unit-conversions/", payload, format="json")
    assert created.status_code == 201
    assert created.json()["description"] == "1 box = 1.080000 m2"
    assert AuditEvent.objects.filter(action="unit_conversion.created").exists()


def test_conversion_to_base_unit_is_rejected(client_for, owner, units, materials):
    product = materials["tile"].product
    payload = {"product": str(product.id), "unit": str(units["m2"].id), "factor": "1"}
    response = client_for(owner).post("/api/v1/unit-conversions/", payload, format="json")
    assert response.status_code == 400


# --- Organization isolation ------------------------------------------------------


def test_other_organization_catalogue_is_invisible(
    client_for, owner, other_org, make_user, materials
):
    other_units = {u.code: u for u in UnitOfMeasure.objects.filter(organization=other_org)}
    foreign = make_item(other_org, other_units, "FOREIGN-1", "Foreign item", "pc")
    client = client_for(owner)
    assert client.get(f"/api/v1/products/{foreign.product_id}/").status_code == 404
    assert client.get(f"/api/v1/variants/{foreign.id}/").status_code == 404
    names = [p["name"] for p in client.get("/api/v1/products/?page_size=100").json()["results"]]
    assert "Foreign item" not in names
    # A foreign unit id in a request body is rejected as if it did not exist.
    response = client.post(
        "/api/v1/products/",
        {"name": "x", "base_unit": str(other_units["pc"].id), "variants": [{"sku": "X-1"}]},
        format="json",
    )
    assert response.status_code == 400
    assert "base_unit" in response.json()["error"]["details"]


def test_anonymous_is_denied(client_for):
    assert client_for(None).get("/api/v1/products/").status_code == 403
