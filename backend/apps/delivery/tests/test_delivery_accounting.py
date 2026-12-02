"""Phase 7 for online orders: the payment is owed to the customer until goods are
handed over; each delivery recognises the revenue for what it handed over and the
first one the delivery charge, on its own account; a refund before shipping
cancels the payment. Stock, revenue, payments and delivery charges reconcile."""

from decimal import Decimal as D

import pytest

from apps.accounting import outbox, reports
from apps.accounting.chart import install_default_chart
from apps.accounting.models import JournalEntry, JournalLine
from apps.accounting.posting import business_today
from apps.accounting.services import create_fiscal_year
from apps.sales.tests.helpers import key

from .test_delivery import deliver, pick, plan_and_send

pytestmark = pytest.mark.django_db
TODAY = business_today()


@pytest.fixture
def books(org):
    install_default_chart(org.pk)
    create_fiscal_year(org.pk, start_date=TODAY.replace(month=1, day=1), user=None)
    return org


def balance(org, code, **filters):
    lines = JournalLine.objects.filter(
        entry__organization=org, entry__status="posted", account__code=code, **filters
    )
    return sum((ln.debit - ln.credit for ln in lines), D(0))


def test_partial_deliveries_recognise_revenue_and_the_delivery_charge_once(
    books, store, cement, paid_order, supervisor, crew, tomorrow, client_for, branch_b,
):  # fmt: skip
    order = paid_order(cement, "10", "210.00")  # 10 x 18.50 + 25.00 delivery
    staff = client_for(supervisor)
    outbox.process_pending()
    # Paid, nothing delivered: the money is owed back to the customer until delivery.
    assert balance(books, "1020") == D("210")
    assert balance(books, "1100", reference=order.number) == D("-210")
    assert balance(books, "4000") == 0 and balance(books, "4100") == 0

    pick(staff, order, picked={0: "6"})
    first = plan_and_send(staff, order, crew, tomorrow)
    detail = staff.get(f"/api/v1/deliveries/{first['id']}/").json()
    assert deliver(staff, first["id"], delivered={detail["lines"][0]["id"]: "4"}).status_code == 200
    outbox.process_pending()
    journal = JournalEntry.objects.get(source_type="delivery", source_id=first["id"])
    assert sorted((ln.account.code, ln.debit, ln.credit) for ln in journal.lines.all()) == [
        ("1100", D("99"), D(0)),
        ("4000", D(0), D("74")),  # 4 of 10 bags
        ("4100", D(0), D("25")),  # the delivery charge, on its own account
    ]
    assert all(ln.branch_id == branch_b.pk for ln in journal.lines.all())
    assert balance(books, "5000") == D("56")  # 4 bags at 14.00

    r = staff.post("/api/v1/pick-lists/", {"order": str(order.pk)}, format="json")
    staff.post(f"/api/v1/pick-lists/{r.json()['id']}/confirm/", {}, format="json")
    second = plan_and_send(staff, order, crew, tomorrow)
    assert deliver(staff, second["id"]).status_code == 200
    outbox.process_pending()
    # Fully delivered: revenue is the order's goods total, the charge was taken once,
    # and the customer's account for the order is settled.
    assert balance(books, "4000") == D("-185") and balance(books, "4100") == D("-25")
    assert balance(books, "1100", reference=order.number) == 0
    assert balance(books, "5000") == D("140")
    assert reports.open_items(books.pk, "receivable") == []
    recon = reports.source_reconciliation(books.pk, date_from=TODAY, date_to=TODAY)
    assert recon["reconciled"], recon
    assert reports.inventory_reconciliation(books.pk)["reconciled"]
    assert reports.trial_balance(books.pk, date_from=TODAY, date_to=TODAY)["balanced"]


def test_refund_before_shipping_cancels_the_payment(
    books, store, cement, paid_order, client_for, make_user, role, branch_b,
    django_capture_on_commit_callbacks,
):  # fmt: skip
    order = paid_order(cement, "2", "62.00")
    manager = client_for(make_user("manager.b", (role("Branch Manager"), branch_b)))
    with django_capture_on_commit_callbacks(execute=True):
        r = manager.post(
            f"/api/v1/online-orders/{order.pk}/refund/",
            {"idempotency_key": key(), "reason": "Customer changed their mind"},
        )
    assert r.status_code == 200, r.content
    outbox.process_pending()
    kinds = sorted(JournalEntry.objects.values_list("source_type", flat=True))
    assert kinds == ["online_payment", "online_refund", "stock"]  # stock: opening balance
    assert balance(books, "1020") == 0
    assert balance(books, "1100") == 0
    assert reports.source_reconciliation(books.pk, date_from=TODAY, date_to=TODAY)["reconciled"]
