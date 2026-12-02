"""Phase 8: quotations keep their prices and convert line for line; credit exposure
counts balances and commitments; overrides need permission, a reason and an audit
record; invoicing on account issues stock and posts a receivable that reconciles."""

import datetime
from decimal import Decimal as D

import pytest

from apps.accounting import outbox, reports
from apps.accounting.models import CashBankAccount
from apps.accounting.posting import business_today
from apps.accounting.services import AllocationInput, create_partner_payment
from apps.audit.models import AuditEvent
from apps.customers.services import set_credit
from apps.inventory.models import StockBalance, StockReservation
from apps.inventory.services import reconcile
from apps.orders.credit import exposure
from apps.orders.models import CreditOverride, Quotation, SalesInvoice, SalesOrder
from apps.pricing.models import PriceList, PriceListLine

from .conftest import item

pytestmark = pytest.mark.django_db
TODAY = business_today()


def error(response):
    return response.json()["error"]["code"]


def new_order(client, doc, customer, lines, **extra):
    r = client.post("/api/v1/sales-orders/", doc(customer, lines, **extra), format="json")
    assert r.status_code == 201, r.content
    return r.json()


def test_quotation_keeps_its_prices_and_converts_line_for_line(
    books, stocked, contractor, salesperson, manager, client_for, doc, units,
):  # fmt: skip
    tile, cement = stocked["tile"], stocked["cement"]
    sales = client_for(salesperson)
    body = doc(contractor, [item(tile, "10"), item(cement, "20", discount_percent="10")],
               project_name="Villa 12, Lusail", terms="Delivery within 7 days.")  # fmt: skip
    r = sales.post("/api/v1/quotations/", body, format="json")
    assert r.status_code == 201, r.content
    q = r.json()
    # Contractors buy at wholesale; the salesperson's 10% needs a manager.
    assert [(ln["unit_price"], ln["line_total"], ln["needs_approval"]) for ln in q["lines"]] == [
        ("30.0000", "300.00", False),
        ("16.6500", "333.00", True),
    ]
    assert (q["subtotal"], q["discount_total"], q["total"]) == ("670.00", "37.00", "633.00")
    assert q["lines"][0]["price_snapshot"]["source"] == "reference_wholesale"
    assert q["payment_terms_days"] == 30 and q["customer_name"] == "Al Noor Contracting"

    url = f"/api/v1/quotations/{q['id']}"
    assert sales.post(f"{url}/submit/").json()["status"] == "pending_approval"
    assert sales.post(f"{url}/approve/", {}).status_code == 403
    assert error(sales.post(f"{url}/accept/", {})) == "invalid_status"
    boss = client_for(manager)
    approved = boss.post(f"{url}/approve/", {"note": "Big project"}).json()
    assert approved["status"] == "approved" and approved["approved_by_name"]

    # The price list changes after the quotation was given: the quote does not.
    special = PriceList.objects.create(organization=books, code="ALNOOR", name="Al Noor",
                                       kind="customer", customer=contractor)  # fmt: skip
    PriceListLine.objects.create(price_list=special, variant=tile, unit=units["m2"], price=D("25"))
    assert sales.post(f"{url}/accept/", {"customer_reference": "PO-778"}).status_code == 200
    r = sales.post(f"{url}/convert/")
    assert r.status_code == 201, r.content
    order = r.json()
    assert order["status"] == "draft" and order["quotation_number"] == q["number"]
    assert order["customer_reference"] == "PO-778" and order["project_name"] == "Villa 12, Lusail"
    keys = ["line_no", "variant", "unit", "quantity", "base_quantity", "resolved_unit_price",
            "unit_price", "line_total", "price_snapshot"]  # fmt: skip
    assert [{k: ln[k] for k in keys} for ln in order["lines"]] == [
        {k: ln[k] for k in keys} for ln in q["lines"]
    ]
    assert (order["subtotal"], order["discount_total"], order["total"]) == (
        "670.00",
        "37.00",
        "633.00",
    )
    # Converted once only, and the quotation is closed.
    assert error(sales.post(f"{url}/convert/")) == "already_converted"
    assert sales.get(url + "/").json()["sales_order_number"] == order["number"]
    assert SalesOrder.objects.count() == 1
    actions = set(AuditEvent.objects.values_list("action", flat=True))
    assert {"quotation.created", "quotation.approved", "quotation.converted"} <= actions


def test_expired_quotations_cannot_be_accepted_and_drafts_reprice(
    books, stocked, retail, salesperson, client_for, doc,
):  # fmt: skip
    sales = client_for(salesperson)
    cement = stocked["cement"]
    q = sales.post("/api/v1/quotations/", doc(retail, [item(cement, "2")]), format="json").json()
    url = f"/api/v1/quotations/{q['id']}"
    # A draft can be changed; standard prices are approved on submit.
    r = sales.put(url + "/", doc(retail, [item(cement, "4")]), format="json")
    assert r.json()["total"] == "74.00"
    assert sales.post(f"{url}/submit/").json()["status"] == "approved"
    assert error(sales.put(url + "/", doc(retail, [item(cement, "1")]), format="json")) == (
        "invalid_status"
    )
    Quotation.objects.filter(pk=q["id"]).update(valid_until=TODAY - datetime.timedelta(days=1))
    assert sales.get(url + "/").json()["is_expired"] is True
    assert error(sales.post(f"{url}/accept/", {})) == "quotation_expired"
    # Revising puts it back to draft for new prices and a new date.
    assert sales.post(f"{url}/revise/").json()["status"] == "draft"
    body = doc(retail, [item(cement, "4")], valid_until=(TODAY + datetime.timedelta(7)).isoformat())
    assert sales.put(url + "/", body, format="json").status_code == 200
    sales.post(f"{url}/submit/")
    assert sales.post(f"{url}/accept/", {}).json()["status"] == "accepted"


def test_credit_exposure_counts_balances_and_commitments_and_overrides_are_audited(
    books, stocked, contractor, salesperson, manager, owner, client_for, doc,
):  # fmt: skip
    cement = stocked["cement"]
    sales, boss = client_for(salesperson), client_for(manager)
    first = new_order(sales, doc, contractor, [item(cement, "30")])  # 555.00
    second = new_order(sales, doc, contractor, [item(cement, "30")])
    assert sales.post(f"/api/v1/sales-orders/{first['id']}/confirm/", {}).status_code == 200
    check = sales.get(f"/api/v1/sales-orders/{second['id']}/credit-check/").json()
    assert (check["exposure"], check["exposure_after"], check["within_limit"]) == (
        "555.00", "1110.00", False,
    )  # fmt: skip

    url = f"/api/v1/sales-orders/{second['id']}/confirm/"
    r = sales.post(url, {})
    assert r.status_code == 409 and error(r) == "credit_limit_exceeded"
    assert r.json()["error"]["details"]["credit"]["available"] == "445.00"
    # A salesperson may not override, and the attempt is audited.
    assert sales.post(url, {"override_reason": "Good customer"}).status_code == 403
    assert AuditEvent.objects.filter(action="credit.override_refused").count() == 1
    assert not StockReservation.objects.filter(reference=second["number"]).exists()
    # A branch manager may, with a reason; the override is kept with the order.
    r = boss.post(url, {"override_reason": "Owner agreed, cheque on Sunday"})
    assert r.status_code == 200, r.content
    assert r.json()["credit_override_reason"] == "Owner agreed, cheque on Sunday"
    override = CreditOverride.objects.get()
    assert (override.exposure, override.order_amount, override.credit_limit) == (
        D("555"), D("555"), D("1000"),
    )  # fmt: skip
    assert AuditEvent.objects.filter(action="credit.overridden").count() == 1

    # Invoicing moves the amount from open orders to the invoice; posting it moves it
    # to the ledger. Exposure stays the same until the customer pays.
    sales_mgr = client_for(manager)
    assert sales_mgr.post(f"/api/v1/sales-orders/{first['id']}/invoice/", {}).status_code == 201
    e = exposure(contractor)
    assert (e.open_orders, e.unposted_invoices, e.receivable, e.exposure) == (
        D("555"), D("555"), D(0), D("1110"),
    )  # fmt: skip
    outbox.process_pending()
    e = exposure(contractor)
    assert (e.unposted_invoices, e.receivable, e.exposure) == (D(0), D("555"), D("1110"))
    invoice = SalesInvoice.objects.get()
    create_partner_payment(
        books.pk, direction="customer_receipt", date=TODAY, amount=D("555"), customer=contractor,
        cash_bank=CashBankAccount.objects.get(organization=books, name="Main bank account"),
        allocations=[AllocationInput(invoice.number, D("555"))], user=owner,
    )  # fmt: skip
    assert exposure(contractor).exposure == D("555")

    # A customer on hold cannot buy on account even within the limit.
    set_credit(contractor, user=owner, reason="Cheque bounced", credit_hold=True)
    third = new_order(sales, doc, contractor, [item(cement, "1")])
    r = sales.post(f"/api/v1/sales-orders/{third['id']}/confirm/", {})
    assert error(r) == "credit_hold"


def test_retail_customer_pays_in_advance_to_buy_on_account(
    books, stocked, retail, salesperson, owner, client_for, doc,
):  # fmt: skip
    """No credit limit: a payment in advance is what lets the order through."""
    sales = client_for(salesperson)
    order = new_order(sales, doc, retail, [item(stocked["cement"], "2")])  # 37.00
    url = f"/api/v1/sales-orders/{order['id']}/confirm/"
    assert error(sales.post(url, {})) == "credit_limit_exceeded"
    create_partner_payment(
        books.pk, direction="customer_receipt", date=TODAY, amount=D("37"), customer=retail,
        cash_bank=CashBankAccount.objects.get(organization=books, name="Till cash"), user=owner,
    )  # fmt: skip
    assert exposure(retail).exposure == D("-37")
    assert sales.post(url, {}).status_code == 200


def test_partial_invoicing_issues_stock_posts_receivables_and_reconciles(
    books, stocked, contractor, salesperson, manager, client_for, doc, warehouse_a,
):  # fmt: skip
    cement, tile = stocked["cement"], stocked["tile"]
    sales, boss = client_for(salesperson), client_for(manager)
    order = new_order(sales, doc, contractor,
                      [item(cement, "10"), item(tile, "7.2", discount_percent="0")])  # fmt: skip
    oid = order["id"]
    assert sales.post(f"/api/v1/sales-orders/{oid}/confirm/", {}).status_code == 200
    balance = StockBalance.objects.get(variant=cement, warehouse=warehouse_a)
    assert balance.reserved == D("10")
    # A salesperson cannot hand goods over; the manager invoices part.
    cement_line, tile_line = (
        ln["id"] for ln in sales.get(f"/api/v1/sales-orders/{oid}/").json()["lines"]
    )
    part = {"lines": [{"order_line": cement_line, "quantity": "4"}]}
    assert (
        sales.post(f"/api/v1/sales-orders/{oid}/invoice/", part, format="json").status_code == 403
    )
    r = boss.post(f"/api/v1/sales-orders/{oid}/invoice/", part, format="json")
    assert r.status_code == 201, r.content
    first = r.json()
    assert (first["total"], first["due_date"]) == (
        "74.00", (TODAY + datetime.timedelta(30)).isoformat(),
    )  # fmt: skip
    too_many = {"lines": [{"order_line": cement_line, "quantity": "7"}]}
    assert error(boss.post(f"/api/v1/sales-orders/{oid}/invoice/", too_many, format="json")) == (
        "over_invoiced"
    )
    detail = boss.get(f"/api/v1/sales-orders/{oid}/").json()
    assert detail["status"] == "partly_invoiced" and detail["invoiced_total"] == "74.00"
    assert error(boss.post(f"/api/v1/sales-orders/{oid}/cancel/", {"reason": "x"})) == (
        "invalid_status"
    )
    # The rest: what is left, with nothing lost to rounding.
    second = boss.post(f"/api/v1/sales-orders/{oid}/invoice/", {}, format="json").json()
    assert second["total"] == str(D("111.00") + D("216.00"))  # 6 bags + 7.2 m² at 30.00
    detail = boss.get(f"/api/v1/sales-orders/{oid}/").json()
    assert detail["status"] == "invoiced" and detail["invoiced_total"] == detail["total"]
    balance.refresh_from_db()
    assert (balance.on_hand, balance.reserved) == (D("90"), D("0"))
    assert reconcile(books.pk) == []

    outbox.process_pending()
    items = {i["reference"]: i for i in reports.open_items(books.pk, "receivable")}
    assert items[first["number"]]["balance"] == "74.0000"
    assert items[first["number"]]["due_date"] == first["due_date"]
    assert reports.inventory_reconciliation(books.pk)["reconciled"]
    recon = reports.source_reconciliation(books.pk, date_from=TODAY, date_to=TODAY)
    assert recon["reconciled"], recon
    row = next(r for r in recon["rows"] if r["name"] == "Sales invoiced on account")
    assert row["source"] == "401.0000" and row["ledger"] == "401.0000"
    assert reports.trial_balance(books.pk, date_from=TODAY, date_to=TODAY)["balanced"]


def test_cancelling_a_confirmed_order_releases_its_stock(
    books, stocked, contractor, salesperson, manager, client_for, doc, warehouse_a,
):  # fmt: skip
    sales = client_for(salesperson)
    order = new_order(sales, doc, contractor, [item(stocked["cement"], "5")])
    sales.post(f"/api/v1/sales-orders/{order['id']}/confirm/", {})
    url = f"/api/v1/sales-orders/{order['id']}/cancel/"
    # Salespeople do not hold sales.cancel; managers do.
    assert sales.post(url, {"reason": "Customer cancelled"}).status_code == 403
    assert client_for(manager).post(url, {"reason": "Customer cancelled"}).status_code == 200
    balance = StockBalance.objects.get(variant=stocked["cement"], warehouse=warehouse_a)
    assert balance.reserved == 0
    assert exposure(contractor).open_orders == 0


def test_documents_are_scoped_to_branches(
    books, stocked, contractor, salesperson, make_user, role, branch_b, client_for, doc,
):  # fmt: skip
    sales = client_for(salesperson)
    q = sales.post("/api/v1/quotations/", doc(contractor, [item(stocked["cement"], "1")]),
                   format="json").json()  # fmt: skip
    other = client_for(make_user("sales.b", (role("Salesperson"), branch_b)))
    assert other.get(f"/api/v1/quotations/{q['id']}/").status_code == 404
    assert other.get("/api/v1/quotations/").json()["count"] == 0
    # Selling for a branch needs sales.create there.
    assert other.post("/api/v1/quotations/", doc(contractor, [item(stocked["cement"], "1")]),
                      format="json").status_code == 403  # fmt: skip
    assert client_for(None).get("/api/v1/quotations/").status_code == 403
    delivery = client_for(make_user("drv", (role("Delivery Staff"), branch_b)))
    assert delivery.get("/api/v1/sales-orders/").status_code == 403
    places = other.get("/api/v1/sales-orders/places/").json()
    assert [b["code"] for b in places["branches"]] == [branch_b.code]
    assert places["warehouses"]  # sales staff can pick a supplying warehouse
    assert delivery.get("/api/v1/sales-orders/places/").status_code == 403
