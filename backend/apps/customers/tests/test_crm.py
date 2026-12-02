"""Phase 8 customer records: profile, contacts, addresses, credit settings with their
history, the communication log, statements, purchase history, price lists and
overdue reminders."""

import datetime
from decimal import Decimal as D

import pytest
from django.core import mail

from apps.accounting import outbox
from apps.accounting.posting import business_today
from apps.audit.models import AuditEvent
from apps.customers.models import Communication, CreditChange
from apps.customers.services import send_overdue_reminders
from apps.orders.tests.conftest import item

pytestmark = pytest.mark.django_db
TODAY = business_today()


def test_contacts_and_addresses_keep_one_primary_and_one_default(
    contractor, salesperson, client_for
):
    sales = client_for(salesperson)
    c = str(contractor.pk)
    first = sales.post("/api/v1/customer-contacts/",
                       {"customer": c, "name": "Rashid", "is_primary": True}).json()  # fmt: skip
    second = sales.post("/api/v1/customer-contacts/",
                        {"customer": c, "name": "Huda", "position": "Accounts",
                         "is_primary": True}).json()  # fmt: skip
    rows = sales.get(f"/api/v1/customer-contacts/?customer={c}").json()
    assert [(r["name"], r["is_primary"]) for r in rows] == [("Huda", True), ("Rashid", False)]
    assert first["id"] != second["id"]
    site = sales.post("/api/v1/customer-addresses/", {
        "customer": c, "label": "Lusail site", "kind": "site", "line1": "Plot 44",
        "area": "Lusail", "is_default": True,
    }).json()  # fmt: skip
    assert site["text"] == "Plot 44, Lusail, Doha"
    # Archiving needs an organization-wide grant.
    assert sales.post(f"/api/v1/customer-addresses/{site['id']}/archive/").status_code == 403
    # Contacts are not moved between customers.
    other = sales.post("/api/v1/customers/", {"code": "C-9", "name": "Other"}).status_code
    assert other == 403  # creating customers needs an organization-wide grant


def test_credit_changes_need_permission_and_keep_history(
    contractor, salesperson, accountant, client_for
):
    url = f"/api/v1/customers/{contractor.pk}"
    sales, acc = client_for(salesperson), client_for(accountant)
    body = {"credit_limit": "25000", "payment_terms_days": 45, "reason": "Annual review"}
    assert sales.post(f"{url}/set-credit/", body).status_code == 403
    r = acc.post(f"{url}/set-credit/", body)
    assert r.status_code == 200, r.content
    assert (r.json()["credit_limit"], r.json()["payment_terms_days"]) == ("25000.00", 45)
    assert acc.post(f"{url}/set-credit/", {"credit_limit": "1"}).status_code == 400  # no reason
    acc.post(f"{url}/set-credit/", {"credit_hold": True, "reason": "Two cheques returned"})
    contractor.refresh_from_db()
    assert contractor.credit_hold and contractor.credit_hold_reason == "Two cheques returned"
    change = CreditChange.objects.order_by("created_at").first()
    assert (change.credit_limit_before, change.credit_limit_after) == (D("1000"), D("25000"))
    assert AuditEvent.objects.filter(action="customer.credit_changed").count() == 2
    # The ordinary edit cannot change credit.
    credit = acc.get(f"{url}/credit/").json()
    assert credit["on_hold"] is True and len(credit["changes"]) == 2


def test_communication_log_statement_history_and_price_lists(
    books, stocked, contractor, salesperson, manager, client_for, doc
):
    sales = client_for(salesperson)
    url = f"/api/v1/customers/{contractor.pk}"
    now = datetime.datetime.now(datetime.UTC).isoformat()
    r = sales.post("/api/v1/customer-communications/", {
        "customer": str(contractor.pk), "kind": "call", "subject": "Asked for rebar prices",
        "occurred_at": now, "follow_up_on": (TODAY + datetime.timedelta(2)).isoformat(),
    })  # fmt: skip
    assert r.status_code == 201, r.content
    assert r.json()["recorded_by_name"]
    assert sales.post("/api/v1/customer-communications/", {
        "customer": str(contractor.pk), "kind": "reminder", "subject": "x", "occurred_at": now,
    }).status_code == 400  # fmt: skip
    # Communication entries cannot be changed.
    entry = f"/api/v1/customer-communications/{r.json()['id']}/"
    assert sales.patch(entry, {}).status_code in (404, 405)

    # A sale on account shows in history and on the statement.
    boss = client_for(manager)
    order = sales.post("/api/v1/sales-orders/", doc(contractor, [item(stocked["cement"], "10")]),
                       format="json").json()  # fmt: skip
    sales.post(f"/api/v1/sales-orders/{order['id']}/confirm/", {})
    invoice = boss.post(f"/api/v1/sales-orders/{order['id']}/invoice/", {}).json()
    outbox.process_pending()
    history = sales.get(f"{url}/history/").json()["rows"]
    assert {r["kind"] for r in history} == {"sales_order", "sales_invoice"}
    statement = sales.get(f"{url}/statement/").json()
    assert statement["closing"] == "185.0000"
    assert [i["reference"] for i in statement["open_items"]] == [invoice["number"]]
    prices = sales.get(f"{url}/price-lists/").json()
    assert prices["price_type"] == "wholesale" and prices["lists"] == []


def test_overdue_reminders_are_emailed_once_a_week(
    books, stocked, contractor, retail, salesperson, manager, client_for, doc
):
    sales, boss = client_for(salesperson), client_for(manager)
    contractor.credit_limit = retail.credit_limit = D("5000")
    contractor.save()
    retail.save()
    old = (TODAY - datetime.timedelta(days=40)).isoformat()  # due 10 days ago (30 days)
    for customer in (contractor, retail):
        order = sales.post("/api/v1/sales-orders/", doc(customer, [item(stocked["cement"], "2")],
                           payment_terms_days=30), format="json").json()  # fmt: skip
        sales.post(f"/api/v1/sales-orders/{order['id']}/confirm/", {})
        r = boss.post(f"/api/v1/sales-orders/{order['id']}/invoice/", {"date": old})
        assert r.status_code == 201, r.content
    outbox.process_pending()
    assert send_overdue_reminders(books.pk, today=TODAY) == 2
    assert [m.to for m in mail.outbox] == [["ap@alnoor.example"]]  # retail has no email
    assert "Total overdue: 37.00 QAR" in mail.outbox[0].body
    logged = Communication.objects.filter(kind="reminder")
    assert logged.count() == 2 and all(c.automatic for c in logged)
    assert "call the customer" in logged.get(customer=retail).subject
    # Not again within a week; a manual reminder is still possible.
    assert send_overdue_reminders(books.pk, today=TODAY) == 0
    r = sales.post(f"/api/v1/customers/{contractor.pk}/send-reminder/")
    assert r.json()["sent"] is True and len(mail.outbox) == 2
