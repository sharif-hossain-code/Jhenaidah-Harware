"""Purchasing endpoints: permissions by role and warehouse, and the gate workflow."""

from decimal import Decimal as D

import pytest

from apps.audit.models import AuditEvent
from apps.inventory.models import StockBalance
from apps.purchasing.models import PurchaseOrder
from apps.suppliers.models import Supplier, SupplierContact

pytestmark = pytest.mark.django_db


@pytest.fixture
def supplier(org):
    return Supplier.objects.create(organization=org, code="QNC", name="Qatar National Cement")


@pytest.fixture
def buyer_a(make_user, role, warehouse_a):
    return make_user("buyer.a", (role("Procurement Officer"), warehouse_a))


@pytest.fixture
def storeman_a(make_user, role, warehouse_a):
    return make_user("store.a", (role("Warehouse Supervisor"), warehouse_a))


@pytest.fixture
def accountant(make_user, role):
    return make_user("accounts", (role("Accountant"), None))


def order_payload(supplier, warehouse, units, materials, quantity="20", submit=True):
    return {
        "supplier": str(supplier.id), "warehouse": str(warehouse.id), "submit": submit,
        "lines": [{"variant": str(materials["cement"].id), "unit": str(units["bag"].id),
                   "quantity": quantity, "unit_price": "14.50"}],
    }  # fmt: skip


def test_po_to_grn_to_stock_over_the_api(client_for, buyer_a, storeman_a, accountant, supplier,
                                         units, materials, warehouse_a):  # fmt: skip
    created = client_for(buyer_a).post(
        "/api/v1/purchase-orders/", order_payload(supplier, warehouse_a, units, materials),
        format="json",
    )  # fmt: skip
    assert created.status_code == 201, created.json()
    order = created.json()
    assert order["status"] == "approved" and order["total"] == "290.00"
    line_id = order["lines"][0]["id"]
    url = f"/api/v1/purchase-orders/{order['id']}"
    delivery = {"freight": "10", "lines": [{"line": line_id, "quantity": "12"}]}
    # Buyers order; storemen receive.
    assert client_for(buyer_a).post(f"{url}/receive/", delivery,
                                    format="json").status_code == 403  # fmt: skip
    received = client_for(storeman_a).post(f"{url}/receive/", delivery, format="json")
    assert received.status_code == 200, received.json()
    body = received.json()
    assert body["status"] == "partially_received"
    assert body["lines"][0]["outstanding_quantity"] == "8.0000"
    assert "total" not in body  # storemen do not see prices
    assert StockBalance.objects.get(variant=materials["cement"]).on_hand == D("12")
    receipts = client_for(storeman_a).get("/api/v1/goods-receipts/").json()["results"]
    assert receipts[0]["number"] == "GRN-000001" and "value" not in receipts[0]["lines"][0]
    assert AuditEvent.objects.filter(action="goods_receipt.created").exists()

    invoice = client_for(accountant).post("/api/v1/supplier-invoices/", {
        "purchase_order": order["id"], "supplier_invoice_number": "QNC-1001",
        "invoice_date": "2026-12-01",
        "lines": [{"line": line_id, "quantity": "12", "unit_price": "14.50"}],
    }, format="json")  # fmt: skip
    assert invoice.status_code == 201, invoice.json()
    assert invoice.json()["status"] == "matched"
    assert client_for(storeman_a).post("/api/v1/supplier-invoices/", {},
                                       format="json").status_code == 403  # fmt: skip


def test_orders_are_scoped_to_warehouses(client_for, buyer_a, owner, supplier, units, materials,
                                         warehouse_b):  # fmt: skip
    payload = order_payload(supplier, warehouse_b, units, materials)
    assert client_for(buyer_a).post("/api/v1/purchase-orders/", payload,
                                    format="json").status_code == 403  # fmt: skip
    other = client_for(owner).post("/api/v1/purchase-orders/", payload, format="json").json()
    assert client_for(buyer_a).get(f"/api/v1/purchase-orders/{other['id']}/").status_code == 404
    assert client_for(buyer_a).get("/api/v1/purchase-orders/").json()["results"] == []


def test_large_orders_wait_for_a_second_person(client_for, buyer_a, owner, supplier, units,
                                               materials, warehouse_a):  # fmt: skip
    created = client_for(buyer_a).post(
        "/api/v1/purchase-orders/",
        order_payload(supplier, warehouse_a, units, materials, quantity="1000"), format="json",
    ).json()  # fmt: skip
    assert created["status"] == "pending_approval"
    url = f"/api/v1/purchase-orders/{created['id']}"
    assert client_for(buyer_a).post(f"{url}/approve/").status_code == 403  # no approve permission
    assert client_for(owner).post(f"{url}/approve/").json()["status"] == "approved"
    assert AuditEvent.objects.filter(action="purchase_order.approved").exists()


def test_draft_lines_can_be_replaced(client_for, buyer_a, supplier, units, materials, warehouse_a):
    created = client_for(buyer_a).post(
        "/api/v1/purchase-orders/",
        order_payload(supplier, warehouse_a, units, materials, submit=False), format="json",
    ).json()  # fmt: skip
    url = f"/api/v1/purchase-orders/{created['id']}/lines/"
    response = client_for(buyer_a).put(url, {"lines": [
        {"variant": str(materials["tile"].id), "unit": str(units["box"].id), "quantity": "10",
         "unit_price": "30", "discount_percent": "5"},
    ]}, format="json")  # fmt: skip
    assert response.status_code == 200, response.json()
    assert response.json()["total"] == "285.00"
    PurchaseOrder.objects.filter(pk=created["id"]).update(status="approved")
    assert client_for(buyer_a).put(url, {"lines": []}, format="json").status_code == 400


def test_policy_and_supplier_contacts(client_for, owner, buyer_a, supplier):
    assert client_for(buyer_a).get("/api/v1/purchasing-policy/").json()["approval_threshold"] \
        == "5000.0000"  # fmt: skip
    assert client_for(buyer_a).patch("/api/v1/purchasing-policy/", {"approval_threshold": "1"},
                                     format="json").status_code == 403  # fmt: skip
    assert client_for(owner).patch("/api/v1/purchasing-policy/", {"approval_threshold": "8000"},
                                   format="json").status_code == 200  # fmt: skip

    contact = {"supplier": str(supplier.id), "name": "Hamad", "phone": "+974 5555 0000",
               "is_primary": True}  # fmt: skip
    created = client_for(buyer_a).post("/api/v1/supplier-contacts/", contact, format="json")
    assert created.status_code == 403  # suppliers.manage is organization-wide
    assert client_for(owner).post("/api/v1/supplier-contacts/", contact,
                                  format="json").status_code == 201  # fmt: skip
    listed = client_for(buyer_a).get("/api/v1/supplier-contacts/", {"supplier": str(supplier.id)})
    assert [c["name"] for c in listed.json()["results"]] == ["Hamad"]
    assert SupplierContact.objects.count() == 1


def test_supplier_return_over_the_api(client_for, buyer_a, storeman_a, supplier, materials,
                                      warehouse_a, stock_in):  # fmt: skip
    stock_in(materials["cement"], warehouse_a, "10", "15")
    payload = {"supplier": str(supplier.id), "warehouse": str(warehouse_a.id),
               "reason": "Hardened bags",
               "lines": [{"variant": str(materials["cement"].id), "quantity": "3"}]}  # fmt: skip
    assert client_for(storeman_a).post("/api/v1/supplier-returns/", payload,
                                       format="json").status_code == 403  # fmt: skip
    created = client_for(buyer_a).post("/api/v1/supplier-returns/", payload, format="json")
    assert created.status_code == 201, created.json()
    assert created.json()["number"] == "RTN-000001"
    assert StockBalance.objects.get(variant=materials["cement"]).on_hand == D("7")


def test_purchase_request_workflow_over_the_api(client_for, buyer_a, owner, supplier, materials,
                                                warehouse_a):  # fmt: skip
    created = client_for(buyer_a).post("/api/v1/purchase-requests/", {
        "warehouse": str(warehouse_a.id), "submit": True,
        "lines": [{"variant": str(materials["cement"].id), "quantity": "40"}],
    }, format="json")  # fmt: skip
    assert created.status_code == 201, created.json()
    url = f"/api/v1/purchase-requests/{created.json()['id']}"
    assert client_for(owner).post(f"{url}/approve/").json()["status"] == "approved"
    converted = client_for(buyer_a).post(f"{url}/convert/", {"supplier": str(supplier.id)},
                                         format="json")  # fmt: skip
    assert converted.json()["status"] == "ordered"
    assert converted.json()["purchase_order_number"] == "PO-000001"
