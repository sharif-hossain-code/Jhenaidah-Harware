"""Suspended sales, voids, returns and refunds, register sessions and cash
reconciliation, and branch scoping of the sales API."""

from decimal import Decimal as D

import pytest

from apps.audit.models import AuditEvent
from apps.inventory.models import StockBalance, StockMovement
from apps.inventory.services import default_location, reconcile
from apps.sales.models import Sale

from .helpers import approval, cash, checkout, key, line

pytestmark = pytest.mark.django_db


def balance(variant, warehouse):
    return StockBalance.objects.get(variant=variant, location=default_location(warehouse))


# --- Suspended sales and voids ------------------------------------------------------


def test_suspend_resume_and_void(
    cashier, manager, branch_a, register_a, warehouse_a, materials, stock_in, till
):
    cement = materials["cement"]
    stock_in(cement, warehouse_a, "10")
    client, session = till(cashier, register_a)
    body = {"session": session["id"], "lines": [line(cement, "2")], "customer_name": "Hold me"}
    parked = client.post("/api/v1/sales/suspend/", body, format="json")
    assert parked.status_code == 201, parked.content
    held = parked.json()
    assert held["status"] == "suspended" and held["number"] == "" and held["total"] == "37.00"
    assert balance(cement, warehouse_a).on_hand == 10  # no stock is held or issued
    listed = client.get("/api/v1/sales/suspended/").json()
    assert [s["id"] for s in listed] == [held["id"]]

    # Resuming completes the same sale with the cart as it is now.
    done = checkout(
        client, session, [line(cement, "3")], [cash("55.50")], suspended_sale=held["id"]
    )
    assert done.status_code == 201, done.content
    assert done.json()["id"] == held["id"] and done.json()["number"] == "INV-A-000001"
    assert balance(cement, warehouse_a).on_hand == 7
    assert client.get("/api/v1/sales/suspended/").json() == []

    # Voiding needs sales.cancel: the cashier needs a manager's approval.
    second = client.post("/api/v1/sales/suspend/", body, format="json").json()
    url = f"/api/v1/sales/{second['id']}/void/"
    refused = client.post(url, {"reason": "Customer left"}, format="json")
    assert refused.status_code == 403 and refused.json()["error"]["code"] == "approval_required"
    token = approval(client, branch_a, "sales.cancel", "manager").json()["token"]
    voided = client.post(url, {"reason": "Customer left", "approval": token}, format="json")
    assert voided.status_code == 200 and voided.json()["status"] == "voided"
    event = AuditEvent.objects.get(action="sale.voided")
    assert event.metadata["approved_by"] == "manager"

    # A completed sale cannot be voided; it is corrected with a return.
    token = approval(client, branch_a, "sales.cancel", "manager").json()["token"]
    completed = client.post(
        f"/api/v1/sales/{held['id']}/void/", {"reason": "x", "approval": token}, format="json"
    )
    assert completed.status_code == 409


# --- Returns and refunds ------------------------------------------------------------


def _sell(client, session, cement, qty="4"):
    r = checkout(
        client, session, [line(cement, qty, discount_percent="0")], [cash(str(D("18.50") * D(qty)))]
    )
    assert r.status_code == 201, r.content
    return r.json()


def _return(client, session, sale, qty, approval_token=None, method="cash", k=None, **extra):
    body = {
        "session": session["id"],
        "sale": sale["id"],
        "idempotency_key": k or key(),
        "lines": [{"sale_line": sale["lines"][0]["id"], "quantity": qty}],
        "reason": "Wrong item",
        "refund_method": method,
        **extra,
    }
    if approval_token:
        body["approval"] = approval_token
    return client.post("/api/v1/sale-returns/", body, format="json")


def test_refunds_need_permission_and_never_exceed_the_sale(
    org, cashier, manager, branch_a, register_a, warehouse_a, materials, stock_in, till, client_for
):
    cement = materials["cement"]
    stock_in(cement, warehouse_a, "10", "14")
    client, session = till(cashier, register_a)
    sale = _sell(client, session, cement)  # 4 bags, 74.00

    refused = _return(client, session, sale, "1")
    assert refused.status_code == 403 and refused.json()["error"]["code"] == "approval_required"

    token = approval(client, branch_a, "sales.refund", "manager").json()["token"]
    k = key()
    first = _return(client, session, sale, "1", token, k=k)
    assert first.status_code == 201, first.content
    ret = first.json()
    assert ret["number"] == "RET-A-000001" and ret["refund_total"] == "18.50"
    assert ret["approved_by"] == "manager"
    # A repeated request returns the same return and refunds nothing more.
    again = _return(client, session, sale, "1", k=k)
    assert again.status_code == 200 and again.json()["id"] == ret["id"]

    # Returned goods are not sellable until inspected.
    b = balance(cement, warehouse_a)
    assert (b.on_hand, b.quarantine) == (D("6"), D("1"))

    token = approval(client, branch_a, "sales.refund", "manager").json()["token"]
    over = _return(client, session, sale, "4", token)
    assert over.status_code == 400 and over.json()["error"]["code"] == "over_return"

    token = approval(client, branch_a, "sales.refund", "manager").json()["token"]
    rest = _return(client, session, sale, "3", token)
    assert rest.status_code == 201 and rest.json()["refund_total"] == "55.50"
    fresh = client.get(f"/api/v1/sales/{sale['id']}/").json()
    assert fresh["refunded_total"] == "74.00" and fresh["refundable"] == "0.00"
    assert Sale.objects.get(pk=sale["id"]).refunded_total == Sale.objects.get(pk=sale["id"]).total
    assert reconcile(org.id) == []

    # The manager inspects: one bag back on the shelf.
    mgr = client_for(manager)
    url = f"/api/v1/sale-returns/{ret['id']}/disposition/"
    line_id = ret["lines"][0]["id"]
    assert (
        client.post(url, {"line": line_id, "disposition": "restocked"}, format="json").status_code
        == 403
    )  # cashiers cannot
    done = mgr.post(url, {"line": line_id, "disposition": "restocked"}, format="json")
    assert done.status_code == 200, done.content
    assert done.json()["lines"][0]["disposition"] == "restocked"
    b = balance(cement, warehouse_a)
    assert (b.on_hand, b.quarantine) == (D("7"), D("3"))
    twice = mgr.post(url, {"line": line_id, "disposition": "damaged"}, format="json")
    assert twice.status_code == 409
    assert reconcile(org.id) == []


@pytest.mark.parametrize("code", ["DOH-HARAJ", "B" * 20])
def test_long_branch_codes_can_sell_and_refund(
    code, cashier, manager, branch_a, register_a, warehouse_a, materials, stock_in, till
):
    """A branch code may have 20 characters and is part of each invoice and refund number."""
    branch_a.code = code
    branch_a.save(update_fields=["code"])
    cement = materials["cement"]
    stock_in(cement, warehouse_a, "10")
    client, session = till(cashier, register_a)
    sale = _sell(client, session, cement)
    assert sale["number"] == f"INV-{code}-000001"

    token = approval(client, branch_a, "sales.refund", "manager").json()["token"]
    refund = _return(client, session, sale, "1", token)
    assert refund.status_code == 201, refund.content
    assert refund.json()["number"] == f"RET-{code}-000001"


def test_partial_refund_of_a_discounted_line(
    cashier, manager, branch_a, register_a, warehouse_a, materials, stock_in, till
):
    cement = materials["cement"]
    stock_in(cement, warehouse_a, "10")
    client, session = till(cashier, register_a)
    token = approval(client, branch_a, "sales.discount", "manager").json()["token"]
    # 3 bags at 18.50 less 10% = 16.65 each, 49.95
    sale = checkout(
        client, session, [line(cement, "3", discount_percent="10")], [cash("49.95")], approval=token
    ).json()
    token = approval(client, branch_a, "sales.refund", "manager").json()["token"]
    r = _return(client, session, sale, "1", token)
    assert r.json()["refund_total"] == "16.65"  # what was paid, not the list price
    token = approval(client, branch_a, "sales.refund", "manager").json()["token"]
    r = _return(client, session, sale, "2", token)
    assert r.json()["refund_total"] == "33.30"


def test_card_refunds_need_a_reference_and_cash_refunds_need_cash(
    cashier, manager, branch_a, register_a, warehouse_a, materials, stock_in, till
):
    cement = materials["cement"]
    stock_in(cement, warehouse_a, "10")
    client, session = till(cashier, register_a, "0.00")
    sale = checkout(
        client,
        session,
        [line(cement, "2")],
        [{"method": "card", "amount": "37.00", "reference": "A1"}],
    ).json()
    token = approval(client, branch_a, "sales.refund", "manager").json()["token"]
    no_ref = _return(client, session, sale, "1", token, method="card")
    assert no_ref.json()["error"]["code"] == "reference_required"
    token = approval(client, branch_a, "sales.refund", "manager").json()["token"]
    no_cash = _return(client, session, sale, "1", token, method="cash")
    assert no_cash.status_code == 400 and no_cash.json()["error"]["code"] == "not_enough_cash"


# --- Register sessions --------------------------------------------------------------


def test_register_close_reconciles_expected_and_counted_cash(
    cashier,
    manager,
    branch_a,
    register_a,
    register_a2,
    warehouse_a,
    materials,
    stock_in,
    till,
    client_for,
):
    cement = materials["cement"]
    stock_in(cement, warehouse_a, "20")
    client, session = till(cashier, register_a, "200.00")
    # One open session per register and per cashier.
    taken = client_for(manager).post(
        "/api/v1/register-sessions/open/",
        {"register": str(register_a.pk), "opening_float": "0"},
        format="json",
    )
    assert taken.status_code == 409
    twice = client.post(
        "/api/v1/register-sessions/open/",
        {"register": str(register_a2.pk), "opening_float": "0"},
        format="json",
    )
    assert twice.status_code == 409
    assert client.get("/api/v1/register-sessions/current/").json()["id"] == session["id"]

    checkout(client, session, [line(cement, "4")], [cash("74.00", "100.00")])
    checkout(
        client,
        session,
        [line(cement, "2")],
        [cash("10.00"), {"method": "card", "amount": "27.00", "reference": "C1"}],
    )
    sale = checkout(client, session, [line(cement, "1")], [cash("18.50")]).json()
    token = approval(client, branch_a, "sales.refund", "manager").json()["token"]
    _return(client, session, sale, "1", token)  # 18.50 cash back
    # Paid out needs pos.cash_adjustment: cashiers ask a manager.
    url = f"/api/v1/register-sessions/{session['id']}/cash/"
    refused = client.post(
        url, {"kind": "paid_out", "amount": "15.00", "reason": "Tea"}, format="json"
    )
    assert refused.status_code == 403
    token = approval(client, branch_a, "pos.cash_adjustment", "manager").json()["token"]
    out = client.post(
        url,
        {"kind": "paid_out", "amount": "15.00", "reason": "Tea", "approval": token},
        format="json",
    )
    assert out.status_code == 201 and out.json()["approved_by"] == "manager"

    # 200 float + (74 + 10 + 18.50) cash - 18.50 refund - 15 paid out = 269.00
    report = client.get(f"/api/v1/register-sessions/{session['id']}/report/").json()
    summary = report["summary"]
    assert summary["expected_cash"] == "269.00"
    assert summary["sales_count"] == 3 and summary["sales_total"] == "129.50"
    assert summary["by_method"]["card"]["taken"] == "27.00"
    assert summary["by_method"]["cash"]["refunded"] == "18.50"

    closed = client.post(
        f"/api/v1/register-sessions/{session['id']}/close/",
        {"counted_cash": "265.00", "note": "Short 4"},
        format="json",
    )
    assert closed.status_code == 200, closed.content
    data = closed.json()
    assert data["session"]["status"] == "closed"
    assert (data["session"]["expected_cash"], data["session"]["difference"]) == ("269.00", "-4.00")
    assert AuditEvent.objects.filter(action="register_session.closed").exists()
    # Closed means closed.
    late = checkout(client, session, [line(cement, "1")], [cash("18.50")])
    assert late.status_code == 400 and late.json()["error"]["code"] == "session_closed"


def test_another_cashier_cannot_close_a_session_but_a_manager_can(
    cashier, cashier2, manager, register_a, till, client_for
):
    _, session = till(cashier, register_a)
    url = f"/api/v1/register-sessions/{session['id']}/close/"
    assert client_for(cashier2).post(url, {"counted_cash": "100"}, format="json").status_code == 403
    assert client_for(manager).post(url, {"counted_cash": "100"}, format="json").status_code == 200


# --- Registers and scoping ----------------------------------------------------------


def test_registers_are_managed_per_branch(
    manager,
    cashier,
    branch_a,
    branch_b,
    warehouse_a,
    warehouse_b,
    register_a,
    register_b,
    client_for,
):
    mgr = client_for(manager)
    codes = [r["code"] for r in mgr.get("/api/v1/registers/").json()["results"]]
    assert codes == ["T1"]
    created = mgr.post(
        "/api/v1/registers/",
        {
            "code": "t3",
            "name": "Till 3",
            "branch": str(branch_a.pk),
            "warehouse": str(warehouse_a.pk),
        },
        format="json",
    )
    assert created.status_code == 201 and created.json()["code"] == "T3"
    wrong_wh = mgr.post(
        "/api/v1/registers/",
        {"code": "T4", "name": "x", "branch": str(branch_a.pk), "warehouse": str(warehouse_b.pk)},
        format="json",
    )
    assert wrong_wh.status_code == 400
    other = mgr.post(
        "/api/v1/registers/",
        {"code": "T5", "name": "x", "branch": str(branch_b.pk), "warehouse": str(warehouse_b.pk)},
        format="json",
    )
    assert other.status_code == 403
    assert (
        client_for(cashier)
        .post(
            "/api/v1/registers/",
            {
                "code": "T6",
                "name": "x",
                "branch": str(branch_a.pk),
                "warehouse": str(warehouse_a.pk),
            },
            format="json",
        )
        .status_code
        == 403
    )


def test_sales_are_scoped_to_branches(
    cashier,
    cashier_b,
    manager_b,
    register_a,
    warehouse_a,
    materials,
    stock_in,
    till,
    client_for,
    client_for_anon=None,
):
    cement = materials["cement"]
    stock_in(cement, warehouse_a, "5")
    client, session = till(cashier, register_a)
    sale = checkout(client, session, [line(cement)], [cash("18.50")]).json()
    assert [s["number"] for s in client.get("/api/v1/sales/").json()["results"]] == ["INV-A-000001"]
    other = client_for(manager_b)
    assert other.get("/api/v1/sales/").json()["results"] == []
    assert other.get(f"/api/v1/sales/{sale['id']}/").status_code == 404
    assert client_for(None).get("/api/v1/sales/").status_code in (401, 403)
    # Cashier B cannot open register A.
    r = client_for(cashier_b).post(
        "/api/v1/register-sessions/open/",
        {"register": str(register_a.pk), "opening_float": "0"},
        format="json",
    )
    assert r.status_code == 403


def test_cost_is_shown_only_with_permission(
    owner, cashier, register_a, warehouse_a, materials, stock_in, till, client_for
):
    cement = materials["cement"]
    stock_in(cement, warehouse_a, "5", "14.25")
    client, session = till(cashier, register_a)
    sale = checkout(client, session, [line(cement, "2")], [cash("37.00")]).json()
    full = client_for(owner).get(f"/api/v1/sales/{sale['id']}/").json()
    assert full["lines"][0]["cost_value"] == "28.5000"
    assert StockMovement.objects.get(document_id=sale["id"]).value == D("-28.5")
