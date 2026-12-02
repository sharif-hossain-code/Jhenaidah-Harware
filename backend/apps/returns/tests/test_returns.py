"""Phase 9: returns of online orders. Asked for within the policy window, authorised by
a manager, received into quarantine, inspected line by line, refunded through the
provider for no more than was paid. Stock, revenue and refunds reconcile."""

import datetime
import re
from decimal import Decimal as D

import pytest

from apps.accounting import outbox, reports
from apps.accounting.chart import install_default_chart
from apps.accounting.posting import business_today
from apps.accounting.services import create_fiscal_year
from apps.audit.models import AuditEvent
from apps.inventory.models import StockBalance, StockMovement
from apps.inventory.services import reconcile
from apps.returns.models import ReturnPolicy
from apps.shop.models import OnlineOrder
from apps.shop.tests.helpers import add, checkout, sandbox_pay

pytestmark = pytest.mark.django_db
TODAY = business_today()
URL = "/api/v1/return-requests/"


@pytest.fixture
def books(org):
    install_default_chart(org.pk)
    create_fiscal_year(org.pk, start_date=(TODAY - datetime.timedelta(days=60)).replace(day=1),
                       user=None)  # fmt: skip
    return org


@pytest.fixture
def cement(materials, stock_in, warehouse_a):
    stock_in(materials["cement"], warehouse_a, "10", "14.00")
    return materials["cement"]


@pytest.fixture
def staff(make_user, role, branch_a, client_for):
    return {
        "cashier": client_for(make_user("cashier", (role("Cashier"), branch_a))),
        "manager": client_for(make_user("manager", (role("Branch Manager"), branch_a))),
    }


@pytest.fixture
def collected(store, shopper, cement, warehouse_a, staff):
    """A paid pickup order of ``qty`` bags, handed over."""

    def _make(qty: str = "2", total: str = "37.00") -> OnlineOrder:
        add(shopper, (cement, qty))
        body = checkout(shopper, total, pickup=warehouse_a).json()
        sandbox_pay(shopper, body["checkout_url"])
        order = OnlineOrder.objects.get(number=body["order"]["number"])
        staff["cashier"].post(f"/api/v1/online-orders/{order.pk}/ready/")
        done = staff["cashier"].post(f"/api/v1/online-orders/{order.pk}/hand-over/")
        assert done.status_code == 200, done.content
        return order

    return _make


def error(r):
    return r.json()["error"]["code"]


def stock(variant, warehouse):
    rows = StockBalance.objects.filter(variant=variant, warehouse=warehouse)
    return (sum(b.on_hand for b in rows), sum(b.quarantine for b in rows),
            sum(b.damaged for b in rows))  # fmt: skip


def ask(client, order, qty, reason="defective"):
    line = order.lines.get()
    return client.post(URL, {"order": str(order.pk), "reason": reason,
                             "lines": [{"order_line": str(line.pk), "quantity": qty}]},
                       format="json")  # fmt: skip


def test_a_return_is_authorised_received_inspected_and_refunded(
    books, collected, cement, warehouse_a, staff,
):  # fmt: skip
    cashier, manager = staff["cashier"], staff["manager"]
    order = collected()
    assert stock(cement, warehouse_a) == (8, 0, 0)
    able = cashier.get(f"{URL}returnable/", {"order": str(order.pk)}).json()
    assert able["window_days"] == 14 and able["lines"][0]["returnable"] == "2.0000"

    r = ask(cashier, order, "1")
    assert r.status_code == 201, r.content
    rma = r.json()
    assert (rma["status"], rma["total"]) == ("requested", "18.50")
    assert re.fullmatch(r"RMA-\d{6}", rma["number"])
    assert rma["policy_snapshot"] == {"window_days": 14, "allow_change_of_mind": True}
    # Never more than was handed over less what open requests already ask back.
    over = ask(cashier, order, "2")
    assert over.status_code == 409 and error(over) == "over_returned"

    one = f"{URL}{rma['id']}/"
    # A cashier asks; only someone with sales.refund authorises.
    assert cashier.post(f"{one}authorise/", {}).status_code == 403
    assert manager.post(f"{one}receive/").status_code == 409  # not authorised yet
    r = manager.post(f"{one}authorise/", {"note": "Faulty batch"})
    assert r.json()["status"] == "authorised"

    # Received goods wait in quarantine at the cost they left with: not sellable.
    assert cashier.post(f"{one}receive/").status_code == 403
    r = manager.post(f"{one}receive/")
    assert r.status_code == 200, r.content
    assert r.json()["lines"][0]["disposition"] == "pending"
    assert stock(cement, warehouse_a) == (8, 1, 0)
    back = StockMovement.objects.get(document_type="return_request")
    assert (back.movement_type, back.bucket, back.value) == ("customer_return", "quarantine",
                                                             D("14"))  # fmt: skip
    early = manager.post(f"{one}refund/")
    assert early.status_code == 409 and error(early) == "inspection_pending"

    line_id = r.json()["lines"][0]["id"]
    assert cashier.post(f"{one}inspect/", {"line": line_id, "disposition": "restocked"}
                        ).status_code == 403  # fmt: skip
    r = manager.post(f"{one}inspect/", {"line": line_id, "disposition": "damaged"})
    assert r.json()["lines"][0]["disposition"] == "damaged"
    assert stock(cement, warehouse_a) == (8, 0, 1)
    again = manager.post(f"{one}inspect/", {"line": line_id, "disposition": "restocked"})
    assert again.status_code == 409

    assert cashier.post(f"{one}refund/").status_code == 403
    r = manager.post(f"{one}refund/")
    assert r.status_code == 200, r.content
    assert (r.json()["status"], r.json()["refund_status"]) == ("refunded", "succeeded")
    order.refresh_from_db()
    assert order.refunded_total == D("18.50") and order.payment_status == "paid"
    assert manager.post(f"{one}refund/").status_code == 409

    # The second bag can still come back; then nothing is left.
    second = ask(cashier, order, "1")
    assert second.status_code == 201
    assert ask(cashier, order, "0.5").status_code == 409

    for action in ("created", "authorised", "received", "inspected", "refunded"):
        assert AuditEvent.objects.filter(action=f"return_request.{action}").exists()
    outbox.process_pending()
    assert reconcile(books.pk) == []
    assert reports.inventory_reconciliation(books.pk)["reconciled"]
    recon = reports.source_reconciliation(books.pk, date_from=TODAY, date_to=TODAY)
    assert recon["reconciled"], recon
    row = next(r for r in recon["rows"] if r["name"] == "Online returns taken back")
    assert row["source"] == row["ledger"] == "18.5000"


def test_eligibility_uses_the_policy_and_the_handover_date(
    books, collected, staff, owner, client_for, org,
):  # fmt: skip
    cashier, manager = staff["cashier"], staff["manager"]
    order = collected("1", "18.50")
    # Only organization-wide store managers change the policy.
    assert manager.patch("/api/v1/return-policy/", {"window_days": 7}, format="json"
                         ).status_code == 403  # fmt: skip
    boss = client_for(owner)
    r = boss.patch("/api/v1/return-policy/", {"window_days": 7, "allow_change_of_mind": False},
                   format="json")  # fmt: skip
    assert r.status_code == 200 and r.json()["window_days"] == 7
    assert AuditEvent.objects.filter(action="return_policy.updated").exists()

    refused = ask(cashier, order, "1", reason="change_of_mind")
    assert refused.status_code == 409 and error(refused) == "not_eligible"
    # A rejection needs a reason and frees the quantity again.
    rma = ask(cashier, order, "1").json()
    assert manager.post(f"{URL}{rma['id']}/reject/", {"note": ""}).status_code == 400
    assert manager.post(f"{URL}{rma['id']}/reject/", {"note": "Used on site"}
                        ).json()["status"] == "rejected"  # fmt: skip
    # The window is counted from the day the goods were handed over.
    order.refresh_from_db()
    OnlineOrder.objects.filter(pk=order.pk).update(
        fulfilled_at=order.fulfilled_at - datetime.timedelta(days=8)
    )
    late = ask(cashier, order, "1")
    assert late.status_code == 409 and error(late) == "return_window_passed"
    ReturnPolicy.objects.filter(organization=org).update(window_days=30)
    fresh = ask(cashier, order, "1")
    assert fresh.status_code == 201
    assert fresh.json()["policy_snapshot"]["window_days"] == 30
    # Cancelling before the goods come back frees the quantity too.
    r = cashier.post(f"{URL}{fresh.json()['id']}/cancel/", {"note": "Customer kept it"})
    assert r.json()["status"] == "cancelled"
    assert ask(cashier, order, "1").status_code == 201


def test_only_handed_over_paid_orders_from_visible_branches(
    store, shopper, cement, warehouse_a, staff, make_user, role, branch_b, client_for,
):  # fmt: skip
    add(shopper, (cement, "1"))
    body = checkout(shopper, "18.50", pickup=warehouse_a).json()
    order = OnlineOrder.objects.get()
    unpaid = ask(staff["cashier"], order, "1")
    assert unpaid.status_code == 409 and error(unpaid) == "not_paid"
    sandbox_pay(shopper, body["checkout_url"])
    waiting = ask(staff["cashier"], order, "1")
    assert waiting.status_code == 409 and error(waiting) == "not_fulfilled"
    other = client_for(make_user("other", (role("Branch Manager"), branch_b)))
    assert ask(other, order, "1").status_code == 400  # not their branch: not found
    assert other.get(URL).json()["results"] == []
    assert client_for(None).get(URL).status_code in (401, 403)
