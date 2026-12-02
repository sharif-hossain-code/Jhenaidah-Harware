"""Phase 7 acceptance: every posted journal balances and cannot be edited; reversals
keep history; a source event posts at most once; closed and locked periods refuse
postings; till sales, cost of sales, stock and payments reconcile; reports agree
with the ledger lines."""

import datetime
from decimal import Decimal as D

import pytest
from django.db import IntegrityError, connection, transaction

from apps.accounting import outbox, reports, services
from apps.accounting.models import (
    EventKind,
    EventStatus,
    JournalEntry,
    JournalKind,
    JournalLine,
    JournalStatus,
    Period,
    PeriodStatus,
    PostingEvent,
)
from apps.accounting.posting import (
    AccountingConflict,
    AccountingError,
    business_today,
    post_journal,
    signed,
)
from apps.audit.models import AuditEvent
from apps.inventory.models import MovementType
from apps.inventory.services import MovementLine, default_location, post_movements
from apps.purchasing import services as purchasing
from apps.sales.tests.helpers import approval, cash, checkout, key, line

pytestmark = pytest.mark.django_db

TODAY = business_today()


def balance(account) -> D:
    lines = JournalLine.objects.filter(account=account, entry__status=JournalStatus.POSTED)
    return sum((ln.debit - ln.credit for ln in lines), D(0))


def code(response):
    return response.json()["error"]["code"]


def manual(org, acct, amount="100", date=TODAY, debit="6100", credit="1030", user=None):
    return post_journal(
        organization_id=org.pk,
        date=date,
        lines=[signed(acct(debit), D(amount)), signed(acct(credit), -D(amount))],
        memo="Rent",
        kind=JournalKind.MANUAL,
        user=user,
    )


# --- The engine -------------------------------------------------------------------


def test_posted_journals_balance_and_cannot_be_changed(books, acct, accountant):
    entry = manual(books, acct, user=accountant)
    assert entry.status == "posted" and entry.number == "JV-000001"
    assert entry.total == D("100")

    with pytest.raises(AccountingError) as exc:
        post_journal(
            organization_id=books.pk, date=TODAY, memo="x", kind=JournalKind.MANUAL,
            lines=[signed(acct("6100"), D("10")), signed(acct("1030"), D("-9.99"))],
        )  # fmt: skip
    assert exc.value.get_codes() == "unbalanced"

    # The model refuses changes...
    entry.memo = "Changed"
    with pytest.raises(PermissionError):
        entry.save()
    with pytest.raises(PermissionError):
        entry.delete()
    with pytest.raises(PermissionError):
        JournalEntry.objects.filter(pk=entry.pk).update(memo="x")
    # ...and so does PostgreSQL, whatever the code does.
    for sql, args in [
        ("UPDATE accounting_journalentry SET memo = 'x' WHERE id = %s", [entry.pk]),
        ("DELETE FROM accounting_journalentry WHERE id = %s", [entry.pk]),
        ("UPDATE accounting_journalline SET debit = 1 WHERE entry_id = %s AND debit > 0",
         [entry.pk]),
        ("DELETE FROM accounting_journalline WHERE entry_id = %s", [entry.pk]),
    ]:  # fmt: skip
        with (
            pytest.raises(Exception, match="immutable"),
            transaction.atomic(),
            connection.cursor() as cursor,
        ):
            cursor.execute(sql, args)
    entry.refresh_from_db()
    assert entry.memo == "Rent" and entry.lines.count() == 2


def test_database_refuses_to_post_an_unbalanced_journal(books, acct, accountant):
    draft = services.save_draft(
        books.pk, date=TODAY, memo="Typo", user=accountant,
        lines=[services.ManualLine(acct("6100"), debit=D("50")),
               services.ManualLine(acct("1030"), credit=D("40"))],
    )  # fmt: skip
    with pytest.raises(AccountingError) as exc:
        from apps.accounting.posting import post_draft

        post_draft(draft, user=accountant)
    assert exc.value.get_codes() == "unbalanced"
    # Bypassing the service does not help: the trigger checks the lines.
    with (
        pytest.raises(Exception, match="does not balance"),
        transaction.atomic(),
        connection.cursor() as cursor,
    ):
        cursor.execute(
            "UPDATE accounting_journalentry SET status = 'posted', number = 'JV-X', "
            "total = 50 WHERE id = %s",
            [draft.pk],
        )
    with (
        pytest.raises(Exception, match="posted after"),
        transaction.atomic(),
        connection.cursor() as cursor,
    ):
        cursor.execute(
            "INSERT INTO accounting_journalentry (id, organization_id, number, date, "
            "period_id, kind, status, source_type, source_id, source_number, memo, "
            "currency, total, created_at, updated_at) SELECT gen_random_uuid(), "
            "organization_id, 'JV-Y', date, period_id, kind, 'posted', '', '', '', memo, "
            "currency, 0, now(), now() FROM accounting_journalentry WHERE id = %s",
            [draft.pk],
        )


def test_reversal_preserves_history(books, acct, accountant):
    entry = manual(books, acct, user=accountant)
    reversal = services.reverse_manual(entry, user=accountant, date=None, reason="Wrong month")
    entry.refresh_from_db()
    assert entry.status == "posted" and entry.memo == "Rent"
    assert reversal.reversal_of_id == entry.pk and reversal.kind == "reversal"
    assert [(ln.account.code, ln.debit, ln.credit) for ln in reversal.lines.all()] == [
        ("6100", D(0), D("100")),
        ("1030", D("100"), D(0)),
    ]
    assert balance(acct("6100")) == 0
    with pytest.raises(AccountingConflict):
        services.reverse_manual(entry, user=accountant, date=None, reason="Again")
    with pytest.raises(AccountingError) as exc:
        services.reverse_manual(reversal, user=accountant, date=None, reason="Undo")
    assert exc.value.get_codes() == "not_manual"


def test_control_accounts_reject_manual_journals(books, acct, accountant):
    with pytest.raises(AccountingError) as exc:
        services.save_draft(
            books.pk, date=TODAY, memo="Fix stock", user=accountant,
            lines=[services.ManualLine(acct("1200"), debit=D("5")),
                   services.ManualLine(acct("5020"), credit=D("5"))],
        )  # fmt: skip
    assert exc.value.get_codes() == "control_account"


def test_duplicate_source_events_do_not_duplicate_journals(books, owner, warehouse_a, materials):
    cement = materials["cement"]
    with transaction.atomic():
        (move,) = post_movements(
            [MovementLine(default_location(warehouse_a), cement, D("10"), MovementType.OPENING,
                          unit_cost=D("14"))],
            user=owner,
        )  # fmt: skip
        # A second enqueue of the same source is ignored.
        assert (
            outbox.enqueue(books.pk, EventKind.STOCK, move.pk, payload={"movement_ids": [move.pk]})
            is None
        )
    event = PostingEvent.objects.get(kind=EventKind.STOCK)
    assert outbox.process(event.pk) == "posted"
    assert outbox.process(event.pk) == "busy"  # already done: nothing happens
    event.refresh_from_db()
    assert JournalEntry.objects.filter(source_type="stock").count() == 1
    # Even posting directly for the same source is refused by the database.
    entry = event.journal
    with pytest.raises(AccountingConflict) as exc:
        post_journal(
            organization_id=books.pk, date=TODAY, memo="again", kind=JournalKind.AUTOMATIC,
            lines=[signed(ln.account, ln.debit - ln.credit) for ln in entry.lines.all()],
            source=("stock", event.source_id, ""),
        )  # fmt: skip
    assert exc.value.get_codes() == "already_posted"
    with pytest.raises(IntegrityError), transaction.atomic():
        PostingEvent.objects.create(
            organization=books, kind=EventKind.STOCK, source_id=event.source_id,
            occurred_at=event.occurred_at,
        )  # fmt: skip


# --- Periods ----------------------------------------------------------------------


def close_earlier(org, period, user):
    """Locking needs every earlier period closed."""
    for earlier in Period.objects.filter(organization=org, start_date__lt=period.start_date):
        services.close_period(earlier, user=user)


def test_closed_and_locked_periods_refuse_postings(books, acct, accountant, make_user, role,
                                                   owner, warehouse_a, materials):  # fmt: skip
    period = Period.objects.get(organization=books, start_date__lte=TODAY, end_date__gte=TODAY)
    clerk = make_user("clerk", (role("Accountant"), None))
    clerk_role = clerk.role_assignments.get().role
    # A bookkeeper who may post but not close periods.
    from apps.access.models import Permission, Role, RoleAssignment

    bookkeeper_role = Role.objects.create(organization=books, name="Bookkeeper")
    bookkeeper_role.permissions.set(
        Permission.objects.filter(code__in=["accounting.view", "accounting.post_journal"])
    )
    RoleAssignment.objects.filter(user=clerk).update(role=bookkeeper_role)
    del clerk_role

    close_earlier(books, period, accountant)
    period = services.close_period(period, user=accountant)
    with pytest.raises(AccountingConflict) as exc:
        manual(books, acct, user=accountant)
    assert exc.value.get_codes() == "period_closed"

    # Business keeps running; its journal waits as an event that needs attention.
    with transaction.atomic():
        post_movements(
            [MovementLine(default_location(warehouse_a), materials["cement"], D("2"),
                          MovementType.OPENING, unit_cost=D("10"))],
            user=owner,
        )  # fmt: skip
    outbox.process_pending()
    event = PostingEvent.objects.get()
    assert (event.status, event.error_code) == ("failed", "period_closed")

    # Someone who may close periods can post into the closed one; a bookkeeper cannot.
    from apps.accounting.posting import check_period

    with pytest.raises(AccountingConflict):
        check_period(period, user=clerk, allow_closed=True)
    event = outbox.retry(event, user=accountant, allow_closed=True)
    assert event.status == "posted" and event.journal.period_id == period.pk

    services.lock_period(period, user=accountant)
    with pytest.raises(AccountingConflict) as exc:
        post_journal(
            organization_id=books.pk, date=TODAY, memo="late", kind=JournalKind.MANUAL,
            lines=[signed(acct("6100"), D("1")), signed(acct("1030"), D("-1"))],
            user=accountant, allow_closed=True,
        )  # fmt: skip
    assert exc.value.get_codes() == "period_locked"
    with pytest.raises(AccountingConflict):
        services.reopen_period(period, user=accountant)


def test_late_events_move_to_an_open_period_and_close_waits_for_them(
    books, acct, accountant, client_for, owner, warehouse_a, materials, make_user, role
):
    period = Period.objects.get(organization=books, start_date__lte=TODAY, end_date__gte=TODAY)
    with transaction.atomic():
        post_movements(
            [MovementLine(default_location(warehouse_a), materials["cement"], D("1"),
                          MovementType.OPENING, unit_cost=D("10"))],
            user=owner,
        )  # fmt: skip
    # Not posted yet: the period cannot close.
    with pytest.raises(AccountingConflict) as exc:
        services.close_period(period, user=accountant)
    assert exc.value.get_codes() == "period_has_unposted"
    outbox.process_pending()
    close_earlier(books, period, accountant)
    services.close_period(period, user=accountant)
    services.lock_period(period, user=accountant)

    with transaction.atomic():
        post_movements(
            [MovementLine(default_location(warehouse_a), materials["cement"], D("1"),
                          MovementType.OPENING, unit_cost=D("10"))],
            user=owner,
        )  # fmt: skip
    outbox.process_pending()
    event = PostingEvent.objects.get(status="failed")
    assert event.error_code == "period_locked"
    later = period.end_date + datetime.timedelta(days=1)
    if not Period.objects.filter(organization=books, start_date__lte=later,
                                 end_date__gte=later).exists():  # fmt: skip
        services.create_fiscal_year(books.pk, start_date=later, user=accountant)

    # Moving it to another date needs accounting.lock_period.
    bookkeeper = make_user("keeper", (role("Accountant"), None))
    from apps.access.models import Permission, Role, RoleAssignment

    limited = Role.objects.create(organization=books, name="Bookkeeper")
    limited.permissions.set(
        Permission.objects.filter(code__in=["accounting.view", "accounting.post_journal"])
    )
    RoleAssignment.objects.filter(user=bookkeeper).update(role=limited)
    url = f"/api/v1/accounting/events/{event.pk}/retry/"
    r = client_for(bookkeeper).post(url, {"post_on": later.isoformat()}, format="json")
    assert r.status_code == 400 and code(r) == "not_allowed"
    r = client_for(accountant).post(url, {"post_on": later.isoformat()}, format="json")
    assert r.status_code == 200 and r.json()["status"] == "posted", r.content
    assert JournalEntry.objects.get(pk=r.json()["journal"]).date == later
    assert AuditEvent.objects.filter(action="accounting.event.retried").exists()


# --- Posting rules ----------------------------------------------------------------


def test_till_sale_return_and_count_reconcile(
    books, acct, org, cashier, manager, branch_a, register_a, warehouse_a, materials, stock_in,
    till, client_for,
):  # fmt: skip
    cement = materials["cement"]
    stock_in(cement, warehouse_a, "10", "14")
    client, session = till(cashier, register_a)
    # 4 bags at 18.50 with 10 % off = 66.60: 50 in cash, the rest by card.
    token = approval(client, branch_a, "sales.discount", "manager").json()["token"]
    r = checkout(
        client, session, [line(cement, "4", discount_percent="10")],
        [cash("50.00"), {"method": "card", "amount": "16.60", "tendered": "16.60",
                         "reference": "A1"}],
        approval=token,
    )  # fmt: skip
    assert r.status_code == 201, r.content
    sale = r.json()
    token = approval(client, branch_a, "sales.refund", "manager").json()["token"]
    r = client.post("/api/v1/sale-returns/", {
        "session": session["id"], "sale": sale["id"], "idempotency_key": key(),
        "lines": [{"sale_line": sale["lines"][0]["id"], "quantity": "1"}],
        "reason": "Wrong item", "refund_method": "cash", "approval": token,
    }, format="json")  # fmt: skip
    assert r.status_code == 201, r.content
    r = client.post(f"/api/v1/register-sessions/{session['id']}/close/",
                    {"counted_cash": "180.00"}, format="json")  # fmt: skip
    assert r.status_code == 200, r.content  # expected 100 + 50 - 16.65 = 133.35: 46.65 over

    # Opening stock, the issue, the restock, the sale, the refund and the count.
    assert outbox.process_pending() == {"posted": 6, "failed": 0, "skipped": 0}
    sale_journal = JournalEntry.objects.get(source_type="pos_sale")
    assert sorted((ln.account.code, ln.debit, ln.credit) for ln in sale_journal.lines.all()) == [
        ("1000", D("50"), D(0)),
        ("1010", D("16.6"), D(0)),
        ("4000", D(0), D("74")),
        ("4010", D("7.4"), D(0)),
    ]
    assert all(ln.branch_id == branch_a.pk for ln in sale_journal.lines.all())
    assert balance(acct("4020")) == D("16.65")  # sales returns
    assert balance(acct("5000")) == D("42")  # 4 issued - 1 returned at 14
    assert balance(acct("6400")) == D("-46.65")  # cash over
    assert balance(acct("1000")) == D("50") - D("16.65") + D("46.65")
    recon = reports.source_reconciliation(books.pk, date_from=TODAY, date_to=TODAY)
    assert recon["reconciled"], recon
    assert reports.inventory_reconciliation(books.pk)["reconciled"]


def test_purchases_payables_payments_and_returns(
    books, acct, bank, owner, accountant, supplier, units, materials, warehouse_a, make_user, role
):  # fmt: skip
    buyer = make_user("buyer", (role("Procurement Officer"), warehouse_a))
    cement = materials["cement"]
    order = purchasing.create_order(
        supplier=supplier, warehouse=warehouse_a, user=buyer,
        lines=[purchasing.OrderLineInput(cement, units["bag"], D("100"), D("14.50"))],
    )  # fmt: skip
    purchasing.submit_order(order, user=buyer)
    ol = order.lines.get()
    purchasing.receive_goods(order, user=buyer, freight=D("40"),
                             lines=[purchasing.ReceiptLineInput(ol.pk, D("60"))])  # fmt: skip
    invoice = purchasing.record_invoice(
        order, supplier_invoice_number="B-1", invoice_date=TODAY, user=buyer,
        due_date=TODAY + datetime.timedelta(days=30),
        lines=[purchasing.InvoiceLineInput(ol.pk, D("60"), D("14.60"))],
    )  # fmt: skip
    returned = (
        purchasing.return_to_supplier(
            supplier=supplier,
            warehouse=warehouse_a,
            reason="Hardened",
            user=buyer,
            lines=[purchasing.ReturnLineInput(cement, D("2"))],
        )
        .lines.get()
        .value
    )  # at average cost
    assert outbox.process_pending()["posted"] == 3

    assert balance(acct("1200")) == D("910") - returned  # 870 + 40 freight, less the return
    assert balance(acct("2020")) == D("-40")  # freight owed to the carrier
    assert balance(acct("2010")) == 0  # received 870 at the order price, all billed
    assert balance(acct("5010")) == D("6")  # billed 0.10 a bag more
    assert balance(acct("2000")) == D("-876") + returned  # bill less the debit note
    items = reports.open_items(books.pk, "payable", party_id=supplier.pk)
    assert {(i["reference"], i["balance"]) for i in items} == {
        (invoice.number, "876.0000"),
        ("RTN-000001", reports.s(-returned)),
    }

    # Pay part of the bill; allocating more than is owed is refused.
    with pytest.raises(AccountingError) as exc:
        services.create_partner_payment(
            books.pk, direction="supplier_payment", supplier=supplier, date=TODAY,
            cash_bank=bank, amount=D("900"), user=accountant,
            allocations=[services.AllocationInput(invoice.number, D("900"))],
        )  # fmt: skip
    assert exc.value.get_codes() == "over_allocated"
    payment = services.create_partner_payment(
        books.pk, direction="supplier_payment", supplier=supplier, date=TODAY, cash_bank=bank,
        amount=D("500"), user=accountant,
        allocations=[services.AllocationInput(invoice.number, D("400"))],
    )  # fmt: skip
    assert payment.unallocated == D("100")
    items = {i["reference"]: i["balance"] for i in
             reports.open_items(books.pk, "payable", party_id=supplier.pk)}  # fmt: skip
    assert items[invoice.number] == "476.0000" and items[payment.number] == "-100.0000"
    assert balance(acct("1030")) == D("-500")

    # Voiding the payment brings the bill back in full.
    services.void_partner_payment(payment, user=accountant, reason="Wrong bank")
    items = {i["reference"]: i["balance"] for i in
             reports.open_items(books.pk, "payable", party_id=supplier.pk)}  # fmt: skip
    assert items == {invoice.number: "876.0000", "RTN-000001": reports.s(-returned)}
    ageing = reports.ageing(books.pk, "payable", as_of=TODAY)
    assert ageing["totals"]["current"] == reports.s(D("876") - returned)

    # Cancelling a posted bill reverses its journal.
    order2 = purchasing.create_order(
        supplier=supplier, warehouse=warehouse_a, user=buyer,
        lines=[purchasing.OrderLineInput(cement, units["bag"], D("10"), D("14.50"))],
    )  # fmt: skip
    purchasing.submit_order(order2, user=buyer)
    ol2 = order2.lines.get()
    purchasing.receive_goods(
        order2, user=buyer, lines=[purchasing.ReceiptLineInput(ol2.pk, D("10"))]
    )
    bill = purchasing.record_invoice(
        order2, supplier_invoice_number="B-2", invoice_date=TODAY, user=buyer,
        lines=[purchasing.InvoiceLineInput(ol2.pk, D("10"), D("14.50"))],
    )  # fmt: skip
    outbox.process_pending()
    purchasing.cancel_invoice(bill, user=buyer)
    outbox.process_pending()
    cancel = JournalEntry.objects.get(source_type=EventKind.SUPPLIER_INVOICE_CANCEL)
    assert cancel.reversal_of.source_id == str(bill.pk)
    assert balance(acct("2010")) == D("-145")  # the second receipt is unbilled again
    assert reports.inventory_reconciliation(books.pk)["reconciled"]


def test_expenses_bank_reconciliation_and_statements(books, acct, bank, accountant):
    expense = services.create_expense(
        books.pk, date=TODAY, account=acct("6100"), paid_from=bank, amount=D("3000"),
        description="December rent", reference="CHQ 15", user=accountant,
    )  # fmt: skip
    fuel = services.create_expense(
        books.pk, date=TODAY, account=acct("6300"), paid_from=bank, amount=D("120.50"),
        description="Fuel", user=accountant,
    )  # fmt: skip
    with pytest.raises(AccountingError):
        services.create_expense(
            books.pk, date=TODAY, account=acct("1200"), paid_from=bank, amount=D("1"),
            description="No", user=accountant,
        )  # fmt: skip
    services.void_expense(fuel, user=accountant, reason="Duplicate")
    assert balance(acct("6300")) == 0 and balance(acct("1030")) == D("-3000")

    rows = services.add_statement_lines(
        bank, user=accountant,
        lines=[services.StatementLineInput(TODAY, "Cheque 15", D("-3000"), "CHQ 15"),
               services.StatementLineInput(TODAY, "Bank charges", D("-12"))],
    )  # fmt: skip
    rent_line = expense.journal.lines.get(account=acct("1030"))
    with pytest.raises(AccountingError) as exc:
        services.match_statement_line(rows[1], rent_line, user=accountant)
    assert exc.value.get_codes() == "amount_mismatch"
    services.match_statement_line(rows[0], rent_line, user=accountant)
    with pytest.raises(AccountingConflict):
        services.match_statement_line(rows[0], rent_line, user=accountant)
    services.unmatch_statement_line(rows[0], user=accountant)
    services.match_statement_line(rows[0], rent_line, user=accountant)
    rent_line.refresh_from_db()
    assert rent_line.entry.status == "posted"  # matching never touches the journal

    tb = reports.trial_balance(books.pk, date_from=TODAY.replace(day=1), date_to=TODAY)
    assert tb["balanced"]
    line_total = sum((ln.debit for ln in JournalLine.objects.filter(entry__status="posted")), D(0))
    assert D(tb["totals"]["debit"]) == line_total
    pl = reports.profit_and_loss(books.pk, date_from=TODAY.replace(day=1), date_to=TODAY)
    assert pl["expenses"] == "3000.0000" and pl["net_profit"] == "-3000.0000"
    bs = reports.balance_sheet(books.pk, as_of=TODAY)
    assert bs["balanced"] and bs["profit_to_date"] == "-3000.0000"
    gl = reports.general_ledger(books.pk, account=acct("1030"), date_from=TODAY.replace(day=1),
                                date_to=TODAY)  # fmt: skip
    assert gl["closing"] == "-3000.0000" and len(gl["rows"]) == 3


# --- API and permissions ----------------------------------------------------------


def test_accounting_api_permissions(books, acct, accountant, owner, make_user, role, branch_a,
                                    client_for, other_org):  # fmt: skip
    cashier = make_user("cashier.x", (role("Cashier"), branch_a))
    manager = make_user("manager.x", (role("Branch Manager"), branch_a))
    # An accountant for one branch only: accounting is organization-wide.
    branch_accountant = make_user("acc.branch", (role("Accountant"), branch_a))
    reads = [
        "/api/v1/accounting/accounts/",
        "/api/v1/accounting/journals/",
        "/api/v1/accounting/overview/",
        "/api/v1/accounting/reports/trial-balance/",
        "/api/v1/accounting/reports/balance-sheet/",
        "/api/v1/accounting/reports/profit-and-loss/",
        "/api/v1/accounting/reports/ageing/?side=payable",
        "/api/v1/accounting/reports/inventory-reconciliation/",
        "/api/v1/accounting/reports/source-reconciliation/",
        "/api/v1/accounting/events/",
        "/api/v1/accounting/periods/",
    ]
    for url in reads:
        assert client_for(accountant).get(url).status_code == 200, url
        assert client_for(owner).get(url).status_code == 200, url
        for user in (cashier, manager, branch_accountant):
            assert client_for(user).get(url).status_code == 403, (url, user.username)
        assert client_for(None).get(url).status_code in (401, 403), url

    staff = client_for(accountant)
    body = {"date": TODAY.isoformat(), "memo": "Prepaid rent", "lines": [
        {"account": str(acct("1300").pk), "debit": "600"},
        {"account": str(acct("1030").pk), "credit": "600"},
    ]}  # fmt: skip
    assert client_for(manager).post("/api/v1/accounting/journals/", body,
                                    format="json").status_code == 403  # fmt: skip
    r = staff.post("/api/v1/accounting/journals/", body, format="json")
    assert r.status_code == 201 and r.json()["status"] == "draft", r.content
    draft = r.json()
    r = staff.post(f"/api/v1/accounting/journals/{draft['id']}/post/", {}, format="json")
    assert r.status_code == 200 and r.json()["number"].startswith("JV-"), r.content
    # Posted: no deleting, no editing.
    assert staff.delete(f"/api/v1/accounting/journals/{draft['id']}/").status_code == 400
    assert staff.put(f"/api/v1/accounting/journals/{draft['id']}/", body,
                     format="json").status_code == 409  # fmt: skip
    r = staff.post(f"/api/v1/accounting/journals/{draft['id']}/reverse/",
                   {"reason": "Not prepaid"}, format="json")  # fmt: skip
    assert r.status_code == 201 and r.json()["reversal_of"] == draft["id"]

    # Another organization's account does not exist for this caller.
    from apps.accounting.chart import install_default_chart
    from apps.accounting.models import Account

    install_default_chart(other_org.pk)
    foreign = Account.objects.get(organization=other_org, code="6100")
    bad = {**body, "lines": [{"account": str(foreign.pk), "debit": "1"},
                             {"account": str(acct("1030").pk), "credit": "1"}]}  # fmt: skip
    r = staff.post("/api/v1/accounting/journals/", bad, format="json")
    assert r.status_code == 400
    assert staff.get(f"/api/v1/accounting/accounts/{foreign.pk}/").status_code == 404

    # Managing the chart and closing periods need their own permissions.
    new_account = {"code": "6150", "name": "Cleaning", "category": "expense"}
    assert client_for(cashier).post("/api/v1/accounting/accounts/", new_account,
                                    format="json").status_code == 403  # fmt: skip
    r = staff.post("/api/v1/accounting/accounts/", new_account, format="json")
    assert r.status_code == 201 and r.json()["type"] == "expense"
    period = Period.objects.get(organization=books, start_date__lte=TODAY, end_date__gte=TODAY)
    r = client_for(manager).post(f"/api/v1/accounting/periods/{period.pk}/close/")
    assert r.status_code == 403
    r = staff.post(f"/api/v1/accounting/periods/{period.pk}/close/")
    assert r.status_code == 200 and r.json()["status"] == PeriodStatus.CLOSED
    assert set(AuditEvent.objects.values_list("action", flat=True)) >= {
        "accounting.journal.drafted",
        "accounting.journal.posted",
        "accounting.journal.reversed",
        "accounting.account.created",
        "accounting.period.closed",
    }


def test_payments_and_expenses_need_record_payment(books, acct, bank, client_for, make_user,
                                                   supplier):  # fmt: skip
    from apps.access.models import Permission, Role

    viewer_role = Role.objects.create(organization=books, name="Auditor")
    viewer_role.permissions.set(Permission.objects.filter(code="accounting.view"))
    viewer = make_user("auditor", (viewer_role, None))
    payer_role = Role.objects.create(organization=books, name="Payables clerk")
    payer_role.permissions.set(
        Permission.objects.filter(code__in=["accounting.view", "accounting.record_payment"])
    )
    payer = make_user("payables", (payer_role, None))
    expense = {"date": TODAY.isoformat(), "account": str(acct("6200").pk),
               "paid_from": str(bank.pk), "amount": "75.00", "description": "Water"}  # fmt: skip
    assert client_for(viewer).post("/api/v1/accounting/expenses/", expense,
                                   format="json").status_code == 403  # fmt: skip
    r = client_for(payer).post("/api/v1/accounting/expenses/", expense, format="json")
    assert r.status_code == 201 and r.json()["journal_number"].startswith("JV-"), r.content
    payment = {
        "direction": "supplier_payment",
        "supplier": str(supplier.pk),
        "date": TODAY.isoformat(),
        "cash_bank": str(bank.pk),
        "amount": "250.00",
    }
    assert client_for(viewer).post("/api/v1/accounting/payments/", payment,
                                   format="json").status_code == 403  # fmt: skip
    r = client_for(payer).post("/api/v1/accounting/payments/", payment, format="json")
    assert r.status_code == 201 and r.json()["unallocated"] == "250.00", r.content
    # Payers cannot post manual journals.
    body = {"date": TODAY.isoformat(), "memo": "x", "lines": []}
    assert client_for(payer).post("/api/v1/accounting/journals/", body,
                                  format="json").status_code == 403  # fmt: skip
    assert EventStatus.PENDING == "pending"
