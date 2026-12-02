"""Phase 8 follow-ups: selling on account at the till, credit notes against sales
invoices, and the quotation PDF."""

import datetime
from decimal import Decimal as D

import pytest

from apps.accounting import outbox, reports
from apps.accounting.posting import business_today
from apps.audit.models import AuditEvent
from apps.inventory.models import StockBalance, StockMovement
from apps.inventory.services import default_location
from apps.orders.credit import exposure
from apps.orders.models import CreditOverride, SalesInvoice
from apps.sales.tests.helpers import approval, cash, checkout, key, line

from .conftest import item

pytestmark = pytest.mark.django_db
TODAY = business_today()


def error(r):
    return r.json()["error"]["code"]


def account(amount: str) -> dict:
    return {"method": "on_account", "amount": amount}


def open_items(org, customer):
    return {
        i["reference"]: i for i in reports.open_items(org.pk, "receivable", party_id=customer.pk)
    }


def test_till_sale_on_account_checks_credit_and_posts_a_receivable(
    books, stocked, contractor, cashier, manager, register_a, branch_a, till,
):  # fmt: skip
    cement = stocked["cement"]
    client, session = till(cashier, register_a)
    cart = [line(cement, "10")]
    total = client.post(
        "/api/v1/sales/quote/",
        {"session": session["id"], "customer": str(contractor.pk), "lines": cart},
        format="json",
    ).json()["total"]
    # On account needs a customer.
    r = checkout(client, session, cart, [account(total)])
    assert r.status_code == 400 and error(r) == "customer_required"

    r = checkout(client, session, cart, [account(total)], customer=str(contractor.pk))
    assert r.status_code == 201, r.content
    sale = r.json()
    assert sale["due_date"] == (TODAY + datetime.timedelta(days=30)).isoformat()
    assert sale["payments"][0]["method"] == "on_account"
    # Counted in exposure before and after it reaches the ledger.
    assert exposure(contractor).unposted_invoices == D(total)
    outbox.process_pending()
    e = exposure(contractor)
    assert (e.unposted_invoices, e.receivable) == (D(0), D(total))
    item_ = open_items(books, contractor)[sale["number"]]
    assert item_["balance"] == f"{D(total):.4f}" and item_["due_date"] == sale["due_date"]

    # Over the limit: refused; a cashier cannot override; a manager's approval can.
    big = [line(cement, "60")]
    big_total = client.post(
        "/api/v1/sales/quote/",
        {"session": session["id"], "customer": str(contractor.pk), "lines": big},
        format="json",
    ).json()["total"]
    r = checkout(client, session, big, [account(big_total)], customer=str(contractor.pk))
    assert r.status_code == 409 and error(r) == "credit_limit_exceeded"
    assert D(r.json()["error"]["details"]["credit"]["exposure"]) == D(total)
    r = checkout(client, session, big, [account(big_total)], customer=str(contractor.pk),
                 credit_override_reason="Regular customer")  # fmt: skip
    assert r.status_code == 403
    assert AuditEvent.objects.filter(action="credit.override_refused").count() == 1
    token = approval(client, branch_a, "customers.credit_override", "manager").json()["token"]
    r = checkout(client, session, big, [account(big_total)], customer=str(contractor.pk),
                 credit_override_reason="Regular customer", credit_approval=token)  # fmt: skip
    assert r.status_code == 201, r.content
    override = CreditOverride.objects.get()
    assert override.approved_by.username == "manager" and override.reason == "Regular customer"

    # A customer on hold cannot be charged even a little.
    contractor.credit_hold, contractor.credit_hold_reason = True, "Cheque returned"
    contractor.save()
    one = client.post(
        "/api/v1/sales/quote/",
        {"session": session["id"], "customer": str(contractor.pk), "lines": [line(cement, "1")]},
        format="json",
    ).json()["total"]
    r = checkout(client, session, [line(cement, "1")], [account(one)],
                 customer=str(contractor.pk))  # fmt: skip
    assert r.status_code == 409 and error(r) == "credit_hold"


def test_till_returns_go_back_to_the_account_and_reconcile(
    books, stocked, contractor, cashier, manager, register_a, branch_a, till,
):  # fmt: skip
    cement = stocked["cement"]
    client, session = till(cashier, register_a)
    cart = [line(cement, "4")]
    quote = client.post(
        "/api/v1/sales/quote/",
        {"session": session["id"], "customer": str(contractor.pk), "lines": cart},
        format="json",
    ).json()
    total, each = D(quote["total"]), D(quote["total"]) / 4
    # Half in cash, half on account.
    half = f"{total / 2:.2f}"
    sale = checkout(client, session, cart, [cash(half), account(half)],
                    customer=str(contractor.pk)).json()  # fmt: skip
    cash_sale = checkout(client, session, [line(cement, "1")], [cash("18.50")]).json()

    def give_back(s, qty, method):
        token = approval(client, branch_a, "sales.refund", "manager").json()["token"]
        body = {
            "session": session["id"], "sale": s["id"], "idempotency_key": key(),
            "lines": [{"sale_line": s["lines"][0]["id"], "quantity": qty}],
            "reason": "Too many", "refund_method": method, "approval": token,
        }  # fmt: skip
        return client.post("/api/v1/sale-returns/", body, format="json")

    # A cash sale cannot be refunded to an account.
    r = give_back(cash_sale, "1", "on_account")
    assert r.status_code == 400 and error(r) == "not_on_account"
    # Only the charged part can go back to the account.
    r = give_back(sale, "3", "on_account")
    assert error(r) == "not_on_account"
    r = give_back(sale, "1", "on_account")
    assert r.status_code == 201, r.content
    assert r.json()["refund_total"] == f"{each:.2f}"
    outbox.process_pending()
    assert open_items(books, contractor)[sale["number"]]["balance"] == f"{D(half) - each:.4f}"
    assert exposure(contractor).exposure == D(half) - each
    recon = reports.source_reconciliation(books.pk, date_from=TODAY, date_to=TODAY)
    assert recon["reconciled"], recon
    row = next(r for r in recon["rows"] if r["name"] == "Till sales on account, less returns")
    assert row["source"] == f"{D(half) - each:.4f}"
    assert reports.trial_balance(books.pk, date_from=TODAY, date_to=TODAY)["balanced"]


def _invoiced(sales_client, boss, doc, customer, lines):
    order = sales_client.post("/api/v1/sales-orders/", doc(customer, lines), format="json").json()
    assert sales_client.post(f"/api/v1/sales-orders/{order['id']}/confirm/", {}).status_code == 200
    r = boss.post(f"/api/v1/sales-orders/{order['id']}/invoice/", {})
    assert r.status_code == 201, r.content
    return r.json()


def test_credit_notes_reduce_the_invoice_and_return_goods_at_cost(
    books, stocked, contractor, salesperson, manager, client_for, doc, warehouse_a,
):  # fmt: skip
    cement = stocked["cement"]
    sales, boss = client_for(salesperson), client_for(manager)
    invoice = _invoiced(sales, boss, doc, contractor, [item(cement, "10")])  # 10 × 18.50
    outbox.process_pending()
    line_id = invoice["lines"][0]["id"]
    url = f"/api/v1/sales-invoices/{invoice['id']}/credit-note/"
    body = {"reason": "Two bags damaged on site", "lines": [
        {"invoice_line": line_id, "quantity": "2", "restock": True}]}  # fmt: skip
    # Credit notes need sales.refund in the branch.
    assert sales.post(url, body, format="json").status_code == 403
    assert boss.post(url, {"reason": "", "lines": body["lines"]}, format="json").status_code == 400

    on_hand = StockBalance.objects.get(variant=cement, location=default_location(warehouse_a))
    before = on_hand.on_hand
    r = boss.post(url, body, format="json")
    assert r.status_code == 201, r.content
    note = r.json()
    assert note["number"].startswith("CN-") and note["total"] == "37.00"
    # The goods wait in quarantine, out of sellable stock, until inspected.
    on_hand.refresh_from_db()
    assert (on_hand.on_hand, on_hand.quarantine) == (before, 2)
    back = StockMovement.objects.get(document_type="credit_note")
    assert (back.movement_type, back.bucket, back.quantity, back.value) == (
        "customer_return", "quarantine", 2, D("28"))  # fmt: skip
    assert AuditEvent.objects.filter(action="credit_note.created").exists()
    credit_line = note["lines"][0]
    assert credit_line["disposition"] == "pending"
    listed = boss.get("/api/v1/sales-invoices/", {"credit_pending": "true"}).json()["results"]
    assert [i["id"] for i in listed] == [invoice["id"]]
    inspect = f"/api/v1/sales-invoices/{invoice['id']}/credit-disposition/"
    choice = {"line": credit_line["id"], "disposition": "restocked"}
    assert sales.post(inspect, choice, format="json").status_code == 403
    r = boss.post(inspect, choice, format="json")
    assert r.status_code == 200, r.content
    assert r.json()["credit_notes"][0]["lines"][0]["disposition"] == "restocked"
    on_hand.refresh_from_db()
    assert (on_hand.on_hand, on_hand.quarantine) == (before + 2, 0)
    again = boss.post(inspect, {**choice, "disposition": "damaged"}, format="json")
    assert again.status_code == 409 and error(again) == "already_inspected"
    assert AuditEvent.objects.filter(action="credit_note.inspected").exists()

    # Exposure drops at once, before the credit note is posted.
    assert exposure(contractor).exposure == D("185.00") - D("37.00")
    over = boss.post(url, {"reason": "x", "lines": [
        {"invoice_line": line_id, "quantity": "9", "restock": False}]}, format="json")  # fmt: skip
    assert over.status_code == 409 and error(over) == "over_credited"
    # The rest is credited without goods coming back (a price allowance).
    rest = boss.post(url, {"reason": "Agreed allowance", "lines": [
        {"invoice_line": line_id, "quantity": "8", "restock": False}]}, format="json")  # fmt: skip
    assert rest.status_code == 201 and rest.json()["total"] == "148.00"
    # One return plus the two lines of the move out of quarantine; the allowance moves nothing.
    assert StockMovement.objects.filter(document_type="credit_note").count() == 3
    fresh = boss.get(f"/api/v1/sales-invoices/{invoice['id']}/").json()
    assert fresh["credited_total"] == fresh["total"] == "185.00"
    assert [c["number"] for c in fresh["credit_notes"]] == [rest.json()["number"], note["number"]]
    assert SalesInvoice.objects.get().credited_total == D("185.00")

    outbox.process_pending()
    assert invoice["number"] not in open_items(books, contractor) or (
        open_items(books, contractor)[invoice["number"]]["balance"] == "0.0000"
    )
    assert exposure(contractor).exposure == 0
    assert reports.inventory_reconciliation(books.pk)["reconciled"]
    recon = reports.source_reconciliation(books.pk, date_from=TODAY, date_to=TODAY)
    assert recon["reconciled"], recon
    row = next(r for r in recon["rows"] if r["name"] == "Credit notes on account")
    assert row["source"] == row["ledger"] == "185.0000"


def test_quotation_pdf_is_what_was_quoted(
    books, stocked, contractor, salesperson, make_user, role, branch_b, client_for, doc,
):  # fmt: skip
    sales = client_for(salesperson)
    q = sales.post("/api/v1/quotations/", doc(contractor, [item(stocked["cement"], "3")],
                   terms="Delivery in 3 days."), format="json").json()  # fmt: skip
    r = sales.get(f"/api/v1/quotations/{q['id']}/pdf/")
    assert r.status_code == 200 and r["Content-Type"] == "application/pdf"
    content = b"".join(r.streaming_content) if r.streaming else r.content
    assert content.startswith(b"%PDF") and len(content) > 1000
    assert f'filename="{q["number"]}.pdf"' in r["Content-Disposition"]
    other = client_for(make_user("sales.b", (role("Salesperson"), branch_b)))
    assert other.get(f"/api/v1/quotations/{q['id']}/pdf/").status_code == 404
    assert client_for(None).get(f"/api/v1/quotations/{q['id']}/pdf/").status_code == 403
