"""Phase 9: reports and dashboards are calculated on the server from source records,
reconcile to them, respect branch and warehouse scope, and export as CSV, XLSX or PDF."""

import io
from decimal import Decimal as D

import pytest
from openpyxl import load_workbook

from apps.accounting.reports import inventory_reconciliation
from apps.audit.models import AuditEvent
from apps.inventory.models import ReorderRule
from apps.sales.models import Sale
from apps.sales.tests.helpers import cash, checkout, line

pytestmark = pytest.mark.django_db
URL = "/api/v1/reports/"


@pytest.fixture
def sold(materials, stock_in, warehouse_a, till, cashier, register_a):
    """Two till sales of cement (2 bags, then 1) from 20 bags bought at 14.00."""
    stock_in(materials["cement"], warehouse_a, "20", "14")
    stock_in(materials["tile"], warehouse_a, "10", "22.5")
    client, session = till(cashier, register_a)
    for bags in ("2", "1"):
        cart = [line(materials["cement"], bags)]
        total = client.post("/api/v1/sales/quote/", {"session": session["id"], "lines": cart},
                            format="json").json()["total"]  # fmt: skip
        assert checkout(client, session, cart, [cash(total)]).status_code == 201
    return Sale.objects.order_by("completed_at")


def test_sales_reports_reconcile_to_sales_and_follow_branches(
    sold, client_for, manager, manager_b, cashier, owner,
):  # fmt: skip
    mgr = client_for(manager)
    r = mgr.get(f"{URL}sales-summary/")
    assert r.status_code == 200, r.content
    body = r.json()
    total = sum((s.total for s in sold), D(0))
    assert body["totals"]["documents"] == 2 and D(body["totals"]["gross"]) == total
    assert [c["key"] for c in body["columns"]][:2] == ["date", "channel"]
    assert body["rows"][0]["channel"] == "Till"
    staff = mgr.get(f"{URL}sales-by-employee/").json()["rows"]
    assert staff[0]["till_sales"] == 2 and D(staff[0]["net"]) == total
    # Another branch sees nothing; a cashier has no reports.
    assert client_for(manager_b).get(f"{URL}sales-summary/").json()["rows"] == []
    assert client_for(cashier).get(f"{URL}sales-summary/").status_code == 403
    # Cost and margins are for organization-wide staff with cost access.
    assert mgr.get(f"{URL}product-profitability/").status_code == 403
    prof = client_for(owner).get(f"{URL}product-profitability/").json()
    cement = next(r for r in prof["rows"] if r["sku"] == "CEM-OPC-50")
    assert (D(cement["quantity"]), D(cement["revenue"]), D(cement["cost"])) == (D(3), total, D(42))
    assert D(cement["margin"]) == total - 42
    keys = [r["key"] for r in mgr.get(URL).json()]
    assert "sales-summary" in keys and "product-profitability" not in keys
    assert mgr.get(f"{URL}nonsense/").status_code == 400
    bad = mgr.get(f"{URL}sales-summary/", {"date_from": "2026-12-05", "date_to": "2026-12-01"})
    assert bad.status_code == 400


def test_stock_reports_equal_the_stock_ledger(sold, client_for, owner, org, warehouse_a,
                                              materials):  # fmt: skip
    ReorderRule.objects.create(organization=org, warehouse=warehouse_a,
                               variant=materials["cement"], min_quantity=50,
                               reorder_quantity=100)  # fmt: skip
    boss = client_for(owner)
    val = boss.get(f"{URL}inventory-valuation/").json()
    assert D(val["totals"]["value"]) == D(inventory_reconciliation(org.pk)["stock_ledger_value"])
    cement = next(r for r in val["rows"] if r["sku"] == "CEM-OPC-50")
    assert (D(cement["on_hand"]), D(cement["value"]), D(cement["average_cost"])) == (
        D(17),
        D(238),
        D(14),
    )
    low = boss.get(f"{URL}low-stock/").json()["rows"]
    assert [(r["sku"], D(r["short_by"])) for r in low] == [("CEM-OPC-50", D(33))]
    slow = boss.get(f"{URL}slow-moving/").json()["rows"]
    assert [(r["sku"], r["last_sold"]) for r in slow] == [("TILE-6060-BG", "Never")]


def test_exports_need_permission_and_are_audited(sold, client_for, manager, owner):
    assert client_for(manager).get(f"{URL}sales-summary/", {"export": "csv"}).status_code == 403
    boss = client_for(owner)
    r = boss.get(f"{URL}sales-summary/", {"export": "csv"})
    assert r.status_code == 200 and r["Content-Type"].startswith("text/csv")
    text = r.content.decode("utf-8-sig").splitlines()
    assert text[0].startswith("Date,Channel") and text[-1].startswith("Total,")
    r = boss.get(f"{URL}sales-summary/", {"export": "xlsx"})
    assert r.status_code == 200
    ws = load_workbook(io.BytesIO(r.content)).active
    assert ws["A1"].value == "Sales summary by day and channel" and ws["A4"].value == "Date"
    assert ws.cell(ws.max_row, 1).value == "Total"
    r = boss.get(f"{URL}inventory-valuation/", {"export": "pdf"})
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    assert boss.get(f"{URL}sales-summary/", {"export": "doc"}).status_code == 400
    assert AuditEvent.objects.filter(action="report.exported").count() == 3


def test_dashboards_match_their_reports_and_permissions(sold, client_for, owner, manager,
                                                        cashier):  # fmt: skip
    boss = client_for(owner)
    for key in ("sales", "stock", "purchasing", "customers", "finance"):
        r = boss.get(f"/api/v1/dashboards/{key}/")
        assert r.status_code == 200, (key, r.content)
        assert r.json()["tiles"]
    sales = boss.get("/api/v1/dashboards/sales/").json()
    net = next(t for t in sales["tiles"] if t["key"] == "net")
    assert net["value"] == boss.get(f"{URL}sales-summary/").json()["totals"]["net"]
    stock = boss.get("/api/v1/dashboards/stock/").json()
    assert stock["tiles"][0]["value"] == boss.get(f"{URL}inventory-valuation/").json()[
        "totals"]["value"]  # fmt: skip
    mgr = client_for(manager)
    assert mgr.get("/api/v1/dashboards/sales/").status_code == 200
    assert mgr.get("/api/v1/dashboards/finance/").status_code == 403
    assert mgr.get("/api/v1/dashboards/customers/").status_code == 403
    assert client_for(cashier).get("/api/v1/dashboards/sales/").status_code == 403
    assert boss.get("/api/v1/dashboards/weather/").status_code == 400
