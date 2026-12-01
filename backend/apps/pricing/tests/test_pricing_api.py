"""Price list, quote, customer and supplier endpoints: permissions and validation."""

from decimal import Decimal as D

import pytest

from apps.access.management.commands.seed_access import sync_permissions
from apps.access.models import Permission, Role
from apps.audit.models import AuditEvent
from apps.customers.models import Customer, CustomerGroup
from apps.pricing.models import PriceList, PriceListLine
from apps.suppliers.models import Supplier

pytestmark = pytest.mark.django_db


@pytest.fixture
def role(org):
    return lambda name: Role.objects.get(organization=org, name=name)


@pytest.fixture
def cashier(make_user, role, branch_a):
    return make_user("cashier", (role("Cashier"), branch_a))


@pytest.fixture
def manager_a(make_user, role, branch_a):
    return make_user("manager.a", (role("Branch Manager"), branch_a))


# --- Quote endpoint ----------------------------------------------------------------


def test_quote_returns_the_resolved_price(client_for, cashier, branch_a, units, materials):
    response = client_for(cashier).post(
        "/api/v1/pricing/quote/",
        {
            "variant": str(materials["tile"].id),
            "quantity": "3",
            "unit": str(units["box"].id),
            "branch": str(branch_a.id),
        },  # fmt: skip
        format="json",
    )
    assert response.status_code == 200, response.json()
    body = response.json()
    assert body["unit_price"] == "50.4000"
    assert body["line_total"] == "151.20"
    assert body["base_quantity"] == "4.3200"
    assert body["source"] == "reference_retail"


def test_quote_for_a_branch_outside_scope_is_forbidden(client_for, cashier, branch_b, materials):
    response = client_for(cashier).post(
        "/api/v1/pricing/quote/",
        {"variant": str(materials["tile"].id), "quantity": "1", "branch": str(branch_b.id)},
        format="json",
    )
    assert response.status_code == 403


def test_rejected_override_answers_403_and_is_audited(client_for, cashier, branch_a, materials):
    response = client_for(cashier).post(
        "/api/v1/pricing/quote/",
        {
            "variant": str(materials["tile"].id),
            "quantity": "1",
            "branch": str(branch_a.id),
            "requested_unit_price": "20",
        },  # fmt: skip
        format="json",
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "price_override_denied"
    event = AuditEvent.objects.get(action="pricing.override_rejected")
    assert event.request_id == response["X-Request-ID"]


def test_manager_override_is_accepted(client_for, manager_a, branch_a, materials):
    response = client_for(manager_a).post(
        "/api/v1/pricing/quote/",
        {
            "variant": str(materials["tile"].id),
            "quantity": "2",
            "branch": str(branch_a.id),
            "requested_unit_price": "30",
        },  # fmt: skip
        format="json",
    )
    assert response.status_code == 200
    assert response.json()["overridden"] is True
    assert response.json()["line_total"] == "60.00"


def test_quote_validation_errors(client_for, cashier, branch_a, units, materials, other_org):
    client = client_for(cashier)
    whole = client.post(
        "/api/v1/pricing/quote/",
        {"variant": str(materials["tile"].id), "quantity": "1.5", "unit": str(units["box"].id)},
        format="json",
    )
    assert whole.status_code == 400
    assert "whole numbers" in str(whole.json())
    no_conversion = client.post(
        "/api/v1/pricing/quote/",
        {"variant": str(materials["tile"].id), "quantity": "1", "unit": str(units["roll"].id)},
        format="json",
    )
    assert no_conversion.status_code == 400
    zero = client.post(
        "/api/v1/pricing/quote/",
        {"variant": str(materials["tile"].id), "quantity": "0"},
        format="json",
    )
    assert zero.status_code == 400


def test_quote_for_a_named_customer_needs_customers_view(
    client_for, make_user, make_role, org, materials
):
    customer = Customer.objects.create(organization=org, code="C1", name="Buyer")
    user = make_user("viewer", (make_role("products.view", name="Viewer"), None))
    payload = {"variant": str(materials["tile"].id), "quantity": "1", "customer": str(customer.id)}
    assert (
        client_for(user).post("/api/v1/pricing/quote/", payload, format="json").status_code == 403
    )


def test_quote_rejects_other_organization_variant(client_for, owner, other_org):
    from apps.catalog.models import UnitOfMeasure
    from conftest import make_item

    other_units = {u.code: u for u in UnitOfMeasure.objects.filter(organization=other_org)}
    foreign = make_item(other_org, other_units, "F-1", "Foreign", "pc", retail_price=D("1"))
    response = client_for(owner).post(
        "/api/v1/pricing/quote/", {"variant": str(foreign.id), "quantity": "1"}, format="json"
    )
    assert response.status_code == 400
    assert "variant" in response.json()["error"]["details"]


# --- Price lists -----------------------------------------------------------------


def test_price_list_crud_and_lines(client_for, owner, units, materials):
    client = client_for(owner)
    created = client.post(
        "/api/v1/price-lists/", {"code": "retail-2027", "name": "Retail 2027", "kind": "retail"}
    )
    assert created.status_code == 201, created.json()
    assert created.json()["code"] == "RETAIL-2027"
    assert created.json()["currency"] == "QAR"
    list_id = created.json()["id"]
    line = {
        "price_list": list_id, "variant": str(materials["tile"].id),
        "unit": str(units["box"].id), "min_quantity": "10", "price": "47.5",
    }  # fmt: skip
    assert client.post("/api/v1/price-list-lines/", line, format="json").status_code == 201
    duplicate = client.post("/api/v1/price-list-lines/", line, format="json")
    assert duplicate.status_code == 400
    no_conversion = client.post(
        "/api/v1/price-list-lines/", {**line, "unit": str(units["roll"].id)}, format="json"
    )
    assert no_conversion.status_code == 400
    listed = client.get(f"/api/v1/price-list-lines/?price_list={list_id}").json()["results"]
    assert [(r["sku"], r["unit_code"], r["price"]) for r in listed] == [
        ("TILE-6060-BG", "box", "47.5000")
    ]
    assert AuditEvent.objects.filter(action="price_list_line.created").count() == 1


def test_price_list_kind_and_target_must_match(client_for, owner, org):
    client = client_for(owner)
    group = CustomerGroup.objects.create(organization=org, code="G", name="G")
    missing = client.post("/api/v1/price-lists/", {"code": "C", "name": "C", "kind": "customer"})
    assert missing.status_code == 400
    wrong = client.post(
        "/api/v1/price-lists/",
        {"code": "R", "name": "R", "kind": "retail", "customer_group": str(group.id)},
    )
    assert wrong.status_code == 400
    dates = client.post(
        "/api/v1/price-lists/",
        {"code": "D", "name": "D", "kind": "promotion", "valid_from": "2026-12-10",
         "valid_to": "2026-12-01"},
    )  # fmt: skip
    assert dates.status_code == 400


def test_branch_viewer_sees_only_organization_and_own_branch_lists(
    client_for, manager_a, org, branch_a, branch_b
):
    PriceList.objects.create(organization=org, code="ORG", name="Org", kind="retail")
    PriceList.objects.create(organization=org, code="A", name="A", kind="retail", branch=branch_a)
    hidden = PriceList.objects.create(
        organization=org, code="B", name="B", kind="retail", branch=branch_b
    )
    client = client_for(manager_a)
    codes = [p["code"] for p in client.get("/api/v1/price-lists/").json()["results"]]
    assert sorted(codes) == ["A", "ORG"]
    assert client.get(f"/api/v1/price-lists/{hidden.id}/").status_code == 404
    assert (
        client.post(
            "/api/v1/price-lists/", {"code": "X", "name": "X", "kind": "retail"}
        ).status_code
        == 403
    )


def test_cashier_cannot_view_price_lists(client_for, cashier):
    assert client_for(cashier).get("/api/v1/price-lists/").status_code == 403


def test_price_line_delete_is_audited(client_for, owner, org, units, materials):
    price_list = PriceList.objects.create(organization=org, code="R", name="R", kind="retail")
    line = PriceListLine.objects.create(
        price_list=price_list, variant=materials["cement"], unit=units["bag"], price=D("18")
    )
    response = client_for(owner).delete(f"/api/v1/price-list-lines/{line.id}/")
    assert response.status_code == 204
    event = AuditEvent.objects.get(action="price_list_line.deleted")
    assert event.metadata["values"]["price"] == "18.0000"


# --- Customers and suppliers -----------------------------------------------------


def test_customer_crud_and_effective_price_type(client_for, owner, org):
    client = client_for(owner)
    group = client.post(
        "/api/v1/customer-groups/",
        {"code": "contr", "name": "Contractors", "price_type": "wholesale"},
    ).json()
    customer = client.post(
        "/api/v1/customers/",
        {"code": "c-001", "name": "Al Noor", "customer_type": "contractor", "group": group["id"]},
        format="json",
    )
    assert customer.status_code == 201
    assert customer.json()["code"] == "C-001"
    assert customer.json()["effective_price_type"] == "wholesale"
    assert client.get("/api/v1/customers/?search=noor").json()["count"] == 1
    duplicate = client.post("/api/v1/customers/", {"code": "C-001", "name": "Other"})
    assert duplicate.status_code == 400


def test_salesperson_manages_customers_cashier_only_views(client_for, make_user, role, cashier):
    salesperson = make_user("sales", (role("Salesperson"), None))
    assert (
        client_for(salesperson).post("/api/v1/customers/", {"code": "A", "name": "A"}).status_code
        == 201
    )
    assert client_for(cashier).get("/api/v1/customers/").status_code == 200
    assert (
        client_for(cashier).post("/api/v1/customers/", {"code": "B", "name": "B"}).status_code
        == 403
    )


def test_supplier_reference_copies_the_conversion_factor(client_for, owner, org, units, materials):
    client = client_for(owner)
    supplier = client.post("/api/v1/suppliers/", {"code": "rak", "name": "RAK Ceramics"}).json()
    payload = {
        "supplier": supplier["id"], "variant": str(materials["tile"].id),
        "supplier_sku": "RAK-6060-B", "purchase_unit": str(units["box"].id), "last_cost": "30",
    }  # fmt: skip
    created = client.post("/api/v1/supplier-products/", payload, format="json")
    assert created.status_code == 201, created.json()
    assert created.json()["purchase_unit_factor"] == "1.440000"
    assert created.json()["currency"] == "QAR"
    again = client.post("/api/v1/supplier-products/", payload, format="json")
    assert again.status_code == 400
    bad_unit = client.post(
        "/api/v1/supplier-products/",
        {**payload, "variant": str(materials["cement"].id), "purchase_unit": str(units["box"].id)},
        format="json",
    )
    assert bad_unit.status_code == 400


def test_suppliers_need_supplier_permissions(client_for, cashier, org):
    Supplier.objects.create(organization=org, code="S", name="S")
    assert client_for(cashier).get("/api/v1/suppliers/").status_code == 403


# --- Permission seeding ----------------------------------------------------------


def test_new_permission_keys_reach_default_roles_once(org, role):
    owner_role = role("Business Owner")
    assert owner_role.permissions.filter(code="pricing.manage").exists()
    # An administrator removes a key; a later sync must not put it back.
    owner_role.permissions.remove(Permission.objects.get(code="pricing.manage"))
    sync_permissions()
    assert not owner_role.permissions.filter(code="pricing.manage").exists()
    # A key that is new to the database is granted to the default roles that list it.
    Permission.objects.filter(code="pricing.override_minimum").delete()
    sync_permissions()
    assert owner_role.permissions.filter(code="pricing.override_minimum").exists()
    assert not role("Cashier").permissions.filter(code="pricing.override_minimum").exists()
