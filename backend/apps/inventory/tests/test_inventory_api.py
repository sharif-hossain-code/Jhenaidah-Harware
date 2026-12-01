"""Inventory endpoints: who may read and change stock, and where."""

from decimal import Decimal as D

import pytest

from apps.audit.models import AuditEvent
from apps.inventory.models import ReorderRule, StockBalance, StockTransfer
from apps.inventory.services import default_location

pytestmark = pytest.mark.django_db


@pytest.fixture
def cashier_a(make_user, role, branch_a):
    return make_user("cashier.a", (role("Cashier"), branch_a))


@pytest.fixture
def supervisor_a(make_user, role, warehouse_a):
    return make_user("sup.a", (role("Warehouse Supervisor"), warehouse_a))


@pytest.fixture
def supervisor_b(make_user, role, warehouse_b):
    return make_user("sup.b", (role("Warehouse Supervisor"), warehouse_b))


@pytest.fixture
def stock_manager_a(make_user, role, warehouse_a):
    return make_user("inv.a", (role("Inventory Manager"), warehouse_a))


@pytest.fixture
def stocked(materials, warehouse_a, warehouse_b, stock_in):
    stock_in(materials["cement"], warehouse_a, "100", "15")
    stock_in(materials["cement"], warehouse_b, "30", "15")
    stock_in(materials["tile"], warehouse_a, "14.4", "22.5")
    return materials


def results(response):
    body = response.json()
    return body["results"] if isinstance(body, dict) and "results" in body else body


def test_stock_is_visible_only_in_scope(client_for, cashier_a, owner, stocked, warehouse_a):
    rows = results(client_for(cashier_a).get("/api/v1/stock-balances/"))
    assert {r["warehouse_code"] for r in rows} == {"WA"}
    assert len(results(client_for(owner).get("/api/v1/stock-balances/"))) == 3
    assert client_for(None).get("/api/v1/stock-balances/").status_code in (401, 403)


def test_other_organizations_see_nothing(client_for, make_user, other_org, stocked):
    from apps.access.models import Role

    outsider = make_user("outsider", (Role.objects.get(organization=other_org,
                                                       name="Business Owner"), None),
                         organization=other_org)  # fmt: skip
    assert results(client_for(outsider).get("/api/v1/stock-balances/")) == []
    assert results(client_for(outsider).get("/api/v1/stock-movements/")) == []


def test_movement_costs_are_hidden_without_cost_permission(client_for, cashier_a, owner, stocked):
    row = results(client_for(cashier_a).get("/api/v1/stock-movements/"))[0]
    assert "unit_cost" not in row and "value" not in row
    row = results(client_for(owner).get("/api/v1/stock-movements/"))[0]
    assert row["unit_cost"] == "22.5000"


def test_reverse_needs_approval_rights_in_that_warehouse(client_for, cashier_a, stock_manager_a,
                                                         supervisor_b, stocked):  # fmt: skip
    movement = results(client_for(stock_manager_a).get("/api/v1/stock-movements/"))[0]
    url = f"/api/v1/stock-movements/{movement['id']}/reverse/"
    assert client_for(cashier_a).post(url, {"reason": "x"}).status_code == 403
    assert client_for(supervisor_b).post(url, {"reason": "x"}).status_code == 403
    response = client_for(stock_manager_a).post(url, {"reason": "Entered twice"}, format="json")
    assert response.status_code == 200, response.json()
    assert response.json()["movement_type"] == "reversal"
    assert AuditEvent.objects.filter(action="stock_movement.reversed").exists()
    again = client_for(stock_manager_a).post(url, {"reason": "x"}, format="json")
    assert again.status_code == 400 and again.json()["error"]["code"] == "already_reversed"


def test_low_stock_report_and_export(client_for, owner, cashier_a, stocked, warehouse_a):
    ReorderRule.objects.create(organization=warehouse_a.organization, warehouse=warehouse_a,
                               variant=stocked["tile"], min_quantity=D("20"),
                               reorder_quantity=D("28.8"))  # fmt: skip
    ReorderRule.objects.create(organization=warehouse_a.organization, warehouse=warehouse_a,
                               variant=stocked["sand"], min_quantity=D("5"))  # fmt: skip
    rows = results(client_for(owner).get("/api/v1/stock-levels/", {"low": "true"}))
    assert [(r["sku"], r["suggested_order"]) for r in rows] == [
        ("SND-WASHED", "5.0000"), ("TILE-6060-BG", "28.8000"),
    ]  # fmt: skip
    assert client_for(cashier_a).get("/api/v1/stock-levels/export/").status_code == 403
    response = client_for(owner).get("/api/v1/stock-levels/export/", {"low": "true"})
    assert response.status_code == 200
    assert response["Content-Type"].startswith("text/csv")
    assert b"TILE-6060-BG" in response.content
    assert AuditEvent.objects.filter(action="report.exported").exists()


def test_valuation_needs_organization_wide_cost_access(client_for, owner, stock_manager_a,
                                                       stocked):  # fmt: skip
    assert client_for(stock_manager_a).get("/api/v1/stock-valuation/").status_code == 403
    body = client_for(owner).get("/api/v1/stock-valuation/").json()
    assert body["total_value"] == "2274.00"  # 130 × 15 + 14.4 × 22.5


def test_transfer_workflow_over_the_api(client_for, supervisor_a, supervisor_b, stock_manager_a,
                                        cashier_a, stocked, warehouse_a, warehouse_b):  # fmt: skip
    payload = {
        "from_warehouse": str(warehouse_a.id), "to_warehouse": str(warehouse_b.id),
        "lines": [{"variant": str(stocked["cement"].id), "quantity": "40"}],
    }  # fmt: skip
    assert client_for(cashier_a).post("/api/v1/stock-transfers/", payload,
                                      format="json").status_code == 403  # fmt: skip
    assert client_for(supervisor_b).post("/api/v1/stock-transfers/", payload,
                                         format="json").status_code == 403  # fmt: skip
    created = client_for(supervisor_a).post("/api/v1/stock-transfers/", payload, format="json")
    assert created.status_code == 201, created.json()
    url = f"/api/v1/stock-transfers/{created.json()['id']}"
    assert client_for(supervisor_a).post(f"{url}/approve/").status_code == 403
    assert client_for(stock_manager_a).post(f"{url}/approve/").status_code == 200
    dispatched = client_for(supervisor_a).post(f"{url}/dispatch/")
    assert dispatched.json()["status"] == "dispatched"
    line_id = dispatched.json()["lines"][0]["id"]
    receive = {"lines": [{"line": line_id, "quantity": "10"}]}
    assert client_for(supervisor_a).post(f"{url}/receive/", receive,
                                         format="json").status_code == 403  # fmt: skip
    partial = client_for(supervisor_b).post(f"{url}/receive/", receive, format="json")
    assert partial.json()["status"] == "partially_received", partial.json()
    assert partial.json()["lines"][0]["in_transit"] == "30.0000"
    level = results(client_for(supervisor_b).get("/api/v1/stock-levels/"))
    assert level[0]["in_transit"] == "30.0000" and level[0]["on_hand"] == "40.0000"
    assert AuditEvent.objects.filter(action="stock_transfer.received").count() == 1


def test_transfers_of_other_warehouses_are_not_found(client_for, supervisor_b, owner, stocked,
                                                     warehouse_a, central_warehouse):  # fmt: skip
    response = client_for(owner).post("/api/v1/stock-transfers/", {
        "from_warehouse": str(warehouse_a.id), "to_warehouse": str(central_warehouse.id),
        "lines": [{"variant": str(stocked["cement"].id), "quantity": "1"}],
    }, format="json")  # fmt: skip
    transfer = StockTransfer.objects.get(pk=response.json()["id"])
    assert (
        client_for(supervisor_b).get(f"/api/v1/stock-transfers/{transfer.pk}/").status_code == 404
    )


def test_adjustment_approval_over_the_api(client_for, supervisor_a, stock_manager_a, stocked,
                                          warehouse_a):  # fmt: skip
    created = client_for(supervisor_a).post("/api/v1/stock-adjustments/", {
        "warehouse": str(warehouse_a.id), "reason": "found", "submit": True,
        "lines": [{"variant": str(stocked["cement"].id), "quantity": "5", "unit_cost": "15"}],
    }, format="json")  # fmt: skip
    assert created.status_code == 201, created.json()
    assert created.json()["status"] == "submitted"
    url = f"/api/v1/stock-adjustments/{created.json()['id']}"
    assert client_for(supervisor_a).post(f"{url}/approve/").status_code == 403
    approved = client_for(stock_manager_a).post(f"{url}/approve/")
    assert approved.json()["status"] == "posted"
    row = StockBalance.objects.get(variant=stocked["cement"], warehouse=warehouse_a)
    assert row.on_hand == D("105")


def test_self_approval_is_refused(client_for, stock_manager_a, stocked, warehouse_a):
    created = client_for(stock_manager_a).post("/api/v1/stock-adjustments/", {
        "warehouse": str(warehouse_a.id), "reason": "theft_loss", "submit": True,
        "lines": [{"variant": str(stocked["cement"].id), "quantity": "-1"}],
    }, format="json")  # fmt: skip
    response = client_for(stock_manager_a).post(
        f"/api/v1/stock-adjustments/{created.json()['id']}/approve/"
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "self_approval"


def test_stocktake_over_the_api(client_for, supervisor_a, stock_manager_a, stocked, warehouse_a):
    created = client_for(supervisor_a).post(
        "/api/v1/stocktakes/", {"warehouse": str(warehouse_a.id)}, format="json"
    )
    assert created.status_code == 201, created.json()
    body = created.json()
    counts = [{"line": ln["id"], "counted_quantity": ln["expected_quantity"]}
              for ln in body["lines"]]  # fmt: skip
    counts[0]["counted_quantity"] = "99"
    url = f"/api/v1/stocktakes/{body['id']}"
    assert client_for(supervisor_a).post(f"{url}/counts/", {"counts": counts},
                                         format="json").status_code == 200  # fmt: skip
    assert client_for(supervisor_a).post(f"{url}/post/").status_code == 403
    posted = client_for(stock_manager_a).post(f"{url}/post/")
    assert posted.json()["status"] == "posted"


def test_reservations_and_reorder_rules(client_for, cashier_a, supervisor_a, stocked, warehouse_a):
    payload = {"warehouse": str(warehouse_a.id), "variant": str(stocked["cement"].id),
               "quantity": "30", "reference": "Quote Q-9"}  # fmt: skip
    assert client_for(cashier_a).post("/api/v1/stock-reservations/", payload,
                                      format="json").status_code == 403  # fmt: skip
    created = client_for(supervisor_a).post("/api/v1/stock-reservations/", payload, format="json")
    assert created.status_code == 201, created.json()
    row = StockBalance.objects.get(location=default_location(warehouse_a),
                                   variant=stocked["cement"])  # fmt: skip
    assert row.available == D("70")
    too_much = client_for(supervisor_a).post(
        "/api/v1/stock-reservations/", {**payload, "quantity": "71"}, format="json"
    )
    assert too_much.status_code == 409
    released = client_for(supervisor_a).post(
        f"/api/v1/stock-reservations/{created.json()['id']}/release/"
    )
    assert released.json()["status"] == "released"

    rule = {"warehouse": str(warehouse_a.id), "variant": str(stocked["tile"].id),
            "min_quantity": "10"}  # fmt: skip
    assert client_for(cashier_a).post("/api/v1/reorder-rules/", rule,
                                      format="json").status_code == 403  # fmt: skip
    assert client_for(supervisor_a).post("/api/v1/reorder-rules/", rule,
                                         format="json").status_code == 201  # fmt: skip


def test_transfer_destinations_list_every_warehouse(
    client_for, supervisor_a, cashier_a, warehouse_a, warehouse_b, central_warehouse
):
    # A supervisor of one warehouse may send stock to any warehouse of the organization.
    url = "/api/v1/stock-transfers/destinations/"
    codes = [w["code"] for w in client_for(supervisor_a).get(url).json()]
    assert codes == ["WA", "WB", "WC"]
    assert client_for(cashier_a).get(url).status_code == 403
