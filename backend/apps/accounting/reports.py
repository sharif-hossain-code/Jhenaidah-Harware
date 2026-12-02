"""Financial reports, computed only from posted journal lines (so every figure can be
traced to the general ledger), plus reconciliations of the ledger against the
business records it summarises."""

from __future__ import annotations

import datetime
from collections import defaultdict
from decimal import Decimal
from typing import Any

from django.db.models import F, Q, QuerySet, Sum
from django.db.models.functions import Coalesce

from .models import (
    DEBIT_NORMAL,
    Account,
    AccountCategory,
    AccountMapping,
    AccountType,
    EventKind,
    EventStatus,
    JournalLine,
    JournalStatus,
    MappingKey,
    PostingEvent,
)
from .posting import ZERO, day_bounds, q_ledger

DEC = Decimal


def s(value: Decimal) -> str:
    return str(q_ledger(value or ZERO))


def posted_lines(organization_id: Any) -> QuerySet[JournalLine]:
    return JournalLine.objects.filter(
        entry__organization_id=organization_id, entry__status=JournalStatus.POSTED
    )


def _sums(qs: QuerySet[JournalLine], *group: str) -> QuerySet[Any]:
    return qs.values(*group).annotate(
        debit=Coalesce(Sum("debit"), ZERO), credit=Coalesce(Sum("credit"), ZERO)
    )


def _natural(account_type: str, debit: Decimal, credit: Decimal) -> Decimal:
    return debit - credit if account_type in DEBIT_NORMAL else credit - debit


def _accounts(organization_id: Any) -> dict[Any, Account]:
    return {a.pk: a for a in Account.objects.filter(organization_id=organization_id)}


def _account_row(account: Account) -> dict[str, Any]:
    return {
        "id": str(account.pk),
        "code": account.code,
        "name": account.name,
        "name_ar": account.name_ar,
        "type": account.type,
        "category": account.category,
    }


# --- Trial balance and general ledger ----------------------------------------------


def trial_balance(
    organization_id: Any, *, date_from: datetime.date, date_to: datetime.date
) -> dict[str, Any]:
    lines = posted_lines(organization_id)
    opening = {
        r["account"]: r["debit"] - r["credit"]
        for r in _sums(lines.filter(entry__date__lt=date_from), "account")
    }
    movement = {
        r["account"]: (r["debit"], r["credit"])
        for r in _sums(
            lines.filter(entry__date__gte=date_from, entry__date__lte=date_to), "account"
        )  # fmt: skip
    }
    rows = []
    totals: defaultdict[str, Decimal] = defaultdict(lambda: ZERO)
    for account in sorted(_accounts(organization_id).values(), key=lambda a: a.code):
        open_ = opening.get(account.pk, ZERO)
        debit, credit = movement.get(account.pk, (ZERO, ZERO))
        if not (open_ or debit or credit):
            continue
        closing = open_ + debit - credit
        row = _account_row(account) | {
            "opening_debit": s(max(open_, ZERO)),
            "opening_credit": s(max(-open_, ZERO)),
            "debit": s(debit),
            "credit": s(credit),
            "closing_debit": s(max(closing, ZERO)),
            "closing_credit": s(max(-closing, ZERO)),
        }
        rows.append(row)
        totals["opening_debit"] += max(open_, ZERO)
        totals["opening_credit"] += max(-open_, ZERO)
        totals["debit"] += debit
        totals["credit"] += credit
        totals["closing_debit"] += max(closing, ZERO)
        totals["closing_credit"] += max(-closing, ZERO)
    total_row = {k: s(totals[k]) for k in (
        "opening_debit", "opening_credit", "debit", "credit", "closing_debit", "closing_credit"
    )}  # fmt: skip
    return {
        "date_from": date_from.isoformat(),
        "date_to": date_to.isoformat(),
        "rows": rows,
        "totals": total_row,
        "balanced": totals["debit"] == totals["credit"]
        and totals["closing_debit"] == totals["closing_credit"],
    }


def general_ledger(
    organization_id: Any, *, account: Account, date_from: datetime.date,
    date_to: datetime.date, branch_id: Any = None,
) -> dict[str, Any]:  # fmt: skip
    lines = posted_lines(organization_id).filter(account=account)
    if branch_id:
        lines = lines.filter(branch_id=branch_id)
    before = lines.filter(entry__date__lt=date_from).aggregate(
        d=Coalesce(Sum("debit"), ZERO), c=Coalesce(Sum("credit"), ZERO)
    )
    sign = 1 if account.debit_normal else -1
    balance = sign * (before["d"] - before["c"])
    opening = balance
    rows = []
    debit_total = credit_total = ZERO
    for line in (
        lines.filter(entry__date__gte=date_from, entry__date__lte=date_to)
        .select_related("entry", "branch")
        .order_by("entry__date", "entry__number", "line_no")
    ):
        balance += sign * (line.debit - line.credit)
        debit_total += line.debit
        credit_total += line.credit
        rows.append({
            "line_id": line.pk,
            "journal_id": str(line.entry_id),
            "date": line.entry.date.isoformat(),
            "number": line.entry.number,
            "memo": line.entry.memo,
            "source_type": line.entry.source_type,
            "source_number": line.entry.source_number,
            "description": line.description,
            "reference": line.reference,
            "party_name": line.party_name,
            "branch": line.branch.code if line.branch else "",
            "debit": s(line.debit),
            "credit": s(line.credit),
            "balance": s(balance),
        })  # fmt: skip
    return {
        "account": _account_row(account),
        "date_from": date_from.isoformat(),
        "date_to": date_to.isoformat(),
        "opening": s(opening),
        "debit": s(debit_total),
        "credit": s(credit_total),
        "closing": s(balance),
        "rows": rows,
    }


# --- Statements ----------------------------------------------------------------------

PL_SECTIONS = [
    AccountCategory.REVENUE,
    AccountCategory.COST_OF_SALES,
    AccountCategory.OTHER_INCOME,
    AccountCategory.EXPENSE,
]


def profit_and_loss(
    organization_id: Any, *, date_from: datetime.date, date_to: datetime.date,
    branch_id: Any = None,
) -> dict[str, Any]:  # fmt: skip
    lines = posted_lines(organization_id).filter(
        entry__date__gte=date_from,
        entry__date__lte=date_to,
        account__type__in=[AccountType.INCOME, AccountType.EXPENSE],
    )
    if branch_id:
        lines = lines.filter(branch_id=branch_id)
    accounts = _accounts(organization_id)
    sections: dict[str, dict[str, Any]] = {
        c: {"category": c, "label": AccountCategory(c).label, "rows": [], "total": ZERO}
        for c in PL_SECTIONS
    }
    for row in _sums(lines, "account"):
        account = accounts[row["account"]]
        amount = _natural(account.type, row["debit"], row["credit"])
        section = sections[account.category]
        section["rows"].append(_account_row(account) | {"amount": s(amount)})
        section["total"] += amount
    for section in sections.values():
        section["rows"].sort(key=lambda r: r["code"])
    revenue = sections[AccountCategory.REVENUE]["total"]
    cost = sections[AccountCategory.COST_OF_SALES]["total"]
    other = sections[AccountCategory.OTHER_INCOME]["total"]
    expenses = sections[AccountCategory.EXPENSE]["total"]
    gross = revenue - cost
    net = gross + other - expenses
    return {
        "date_from": date_from.isoformat(),
        "date_to": date_to.isoformat(),
        "sections": [sec | {"total": s(sec["total"])} for sec in sections.values()],
        "revenue": s(revenue),
        "cost_of_sales": s(cost),
        "gross_profit": s(gross),
        "other_income": s(other),
        "expenses": s(expenses),
        "net_profit": s(net),
    }


BS_GROUPS: dict[str, list[str]] = {
    AccountType.ASSET: [
        AccountCategory.CASH_BANK,
        AccountCategory.RECEIVABLE,
        AccountCategory.INVENTORY,
        AccountCategory.CURRENT_ASSET,
        AccountCategory.FIXED_ASSET,
    ],
    AccountType.LIABILITY: [
        AccountCategory.PAYABLE,
        AccountCategory.CURRENT_LIABILITY,
        AccountCategory.LONG_TERM_LIABILITY,
    ],
    AccountType.EQUITY: [AccountCategory.EQUITY],
}


def balance_sheet(organization_id: Any, *, as_of: datetime.date) -> dict[str, Any]:
    """Assets = liabilities + equity, where equity includes the profit to date that
    has not been closed to retained earnings."""
    lines = posted_lines(organization_id).filter(entry__date__lte=as_of)
    accounts = _accounts(organization_id)
    groups: dict[str, dict[str, Any]] = {}
    totals = dict.fromkeys(BS_GROUPS, ZERO)
    profit = ZERO
    for row in _sums(lines, "account"):
        account = accounts[row["account"]]
        amount = _natural(account.type, row["debit"], row["credit"])
        if account.type == AccountType.INCOME:
            profit += amount
            continue
        if account.type == AccountType.EXPENSE:
            profit -= amount
            continue
        group = groups.setdefault(
            account.category,
            {"category": account.category, "label": account.get_category_display(),
             "rows": [], "total": ZERO},
        )  # fmt: skip
        group["rows"].append(_account_row(account) | {"amount": s(amount)})
        group["total"] += amount
        totals[account.type] += amount
    sections = []
    for account_type, categories in BS_GROUPS.items():
        parts = []
        for category in categories:
            if category in groups:
                group = groups[category]
                group["rows"].sort(key=lambda r: r["code"])
                parts.append(group | {"total": s(group["total"])})
        sections.append({
            "type": account_type,
            "label": AccountType(account_type).label,
            "groups": parts,
            "total": s(totals[account_type]),
        })  # fmt: skip
    equity_total = totals[AccountType.EQUITY] + profit
    liabilities_equity = totals[AccountType.LIABILITY] + equity_total
    return {
        "as_of": as_of.isoformat(),
        "sections": sections,
        "profit_to_date": s(profit),
        "total_assets": s(totals[AccountType.ASSET]),
        "total_liabilities": s(totals[AccountType.LIABILITY]),
        "total_equity": s(equity_total),
        "total_liabilities_and_equity": s(liabilities_equity),
        "balanced": q_ledger(totals[AccountType.ASSET]) == q_ledger(liabilities_equity),
    }


# --- Receivables and payables ------------------------------------------------------

SIDES = {"receivable": AccountCategory.RECEIVABLE, "payable": AccountCategory.PAYABLE}


def _party_field(side: str) -> str:
    return "customer_id" if side == "receivable" else "supplier_id"


def open_items(
    organization_id: Any, side: str, *, party_id: Any = None, as_of: datetime.date | None = None
) -> list[dict[str, Any]]:
    """Unsettled documents on receivables or payables. A positive balance is owed to
    us (receivable) or by us (payable); a negative one is a credit in the party's
    favour (prepayment, debit note, unallocated payment)."""
    party_field = _party_field(side)
    lines = posted_lines(organization_id).filter(account__category=SIDES[side])
    if as_of is not None:
        lines = lines.filter(entry__date__lte=as_of)
    if party_id is not None:
        lines = lines.filter(**{party_field: party_id})
    totals = {
        (row[party_field], row["reference"]): (row["debit"], row["credit"])
        for row in _sums(lines, party_field, "reference")
    }
    # First date, party name and due date of each item.
    detail: dict[tuple[Any, str], dict[str, Any]] = {}
    for line in (
        lines.select_related("entry")
        .order_by("entry__date", "id")
        .only(party_field, "reference", "party_name", "due_date", "entry__date")
    ):
        key = (getattr(line, party_field), line.reference)
        item = detail.setdefault(
            key, {"date": line.entry.date, "party_name": line.party_name, "due_date": None}
        )
        if line.due_date and not item["due_date"]:
            item["due_date"] = line.due_date
        if line.party_name and not item["party_name"]:
            item["party_name"] = line.party_name
    out = []
    for (party, reference), (debit, credit) in totals.items():
        balance = debit - credit if side == "receivable" else credit - debit
        if not q_ledger(balance):
            continue
        info = detail[(party, reference)]
        out.append({
            "party_id": str(party) if party else None,
            "party_name": info["party_name"],
            "reference": reference,
            "date": info["date"].isoformat(),
            "due_date": info["due_date"].isoformat() if info["due_date"] else None,
            "balance": s(balance),
        })  # fmt: skip
    out.sort(key=lambda r: (r["party_name"], r["date"], r["reference"]))
    return out


BUCKETS = [("current", None, 0), ("1_30", 1, 30), ("31_60", 31, 60), ("61_90", 61, 90),
           ("over_90", 91, None)]  # fmt: skip


def ageing(organization_id: Any, side: str, *, as_of: datetime.date) -> dict[str, Any]:
    parties: dict[Any, dict[str, Any]] = {}
    grand = {name: ZERO for name, _, _ in BUCKETS} | {"total": ZERO}
    for item in open_items(organization_id, side, as_of=as_of):
        due = datetime.date.fromisoformat(item["due_date"] or item["date"])
        overdue = (as_of - due).days
        bucket = next(
            name for name, lo, hi in BUCKETS
            if (lo is None or overdue >= lo) and (hi is None or overdue <= hi)
        )  # fmt: skip
        key = item["party_id"] or f"guest:{item['party_name']}"
        party = parties.setdefault(
            key,
            {"party_id": item["party_id"], "party_name": item["party_name"], "items": []}
            | {name: ZERO for name, _, _ in BUCKETS}
            | {"total": ZERO},
        )
        amount = Decimal(item["balance"])
        party[bucket] += amount
        party["total"] += amount
        grand[bucket] += amount
        grand["total"] += amount
        party["items"].append(item | {"days_overdue": max(overdue, 0), "bucket": bucket})
    rows = []
    for party in sorted(parties.values(), key=lambda p: p["party_name"]):
        rows.append({k: (s(v) if isinstance(v, Decimal) else v) for k, v in party.items()})
    return {
        "side": side,
        "as_of": as_of.isoformat(),
        "buckets": [name for name, _, _ in BUCKETS],
        "rows": rows,
        "totals": {k: s(v) for k, v in grand.items()},
    }


def partner_statement(
    organization_id: Any, side: str, *, party_id: Any, date_from: datetime.date,
    date_to: datetime.date,
) -> dict[str, Any]:  # fmt: skip
    party_field = _party_field(side)
    lines = posted_lines(organization_id).filter(
        account__category=SIDES[side], **{party_field: party_id}
    )
    sign = 1 if side == "receivable" else -1
    before = lines.filter(entry__date__lt=date_from).aggregate(
        d=Coalesce(Sum("debit"), ZERO), c=Coalesce(Sum("credit"), ZERO)
    )
    balance = sign * (before["d"] - before["c"])
    opening = balance
    rows = []
    for line in (
        lines.filter(entry__date__gte=date_from, entry__date__lte=date_to)
        .select_related("entry")
        .order_by("entry__date", "entry__number", "line_no")
    ):
        balance += sign * (line.debit - line.credit)
        rows.append({
            "date": line.entry.date.isoformat(),
            "number": line.entry.number,
            "memo": line.entry.memo,
            "reference": line.reference,
            "description": line.description,
            "debit": s(line.debit),
            "credit": s(line.credit),
            "balance": s(balance),
        })  # fmt: skip
    return {
        "side": side,
        "date_from": date_from.isoformat(),
        "date_to": date_to.isoformat(),
        "opening": s(opening),
        "closing": s(balance),
        "rows": rows,
    }


# --- Reconciliations ---------------------------------------------------------------


def _mapped_accounts(organization_id: Any, key: str) -> list[Any]:
    return list(
        AccountMapping.objects.filter(organization_id=organization_id, key=key)
        .values_list("account_id", flat=True)
        .distinct()
    )


def _unposted_stock_value(organization_id: Any) -> tuple[int, Decimal, Decimal]:
    """Stock events not yet in the ledger: (count, inventory value, in-transit value)."""
    from apps.inventory.models import StockMovement

    events = PostingEvent.objects.filter(
        organization_id=organization_id,
        kind=EventKind.STOCK,
        status__in=[EventStatus.PENDING, EventStatus.FAILED],
    )
    ids: list[int] = []
    for payload in events.values_list("payload", flat=True):
        ids += payload.get("movement_ids", [])
    movements = StockMovement.objects.filter(id__in=ids)
    value = movements.aggregate(v=Coalesce(Sum("value"), ZERO))["v"]
    transit = -movements.filter(movement_type__in=["transfer_out", "transfer_in"]).aggregate(
        v=Coalesce(Sum("value"), ZERO)
    )["v"]
    return events.count(), value, transit


def inventory_reconciliation(organization_id: Any) -> dict[str, Any]:
    """The inventory accounts against the stock ledger, overall and by branch."""
    from apps.inventory.models import StockMovement, VariantCost

    movements = StockMovement.objects.filter(organization_id=organization_id)
    stock_value = movements.aggregate(v=Coalesce(Sum("value"), ZERO))["v"]
    cost_value = VariantCost.objects.filter(organization_id=organization_id).aggregate(
        v=Coalesce(Sum("value"), ZERO)
    )["v"]
    transit_value = -movements.filter(movement_type__in=["transfer_out", "transfer_in"]).aggregate(
        v=Coalesce(Sum("value"), ZERO)
    )["v"]
    lines = posted_lines(organization_id)
    inv_accounts = _mapped_accounts(organization_id, MappingKey.INVENTORY)
    git_accounts = _mapped_accounts(organization_id, MappingKey.GOODS_IN_TRANSIT)
    inv = lines.filter(account_id__in=inv_accounts).aggregate(
        v=Coalesce(Sum(F("debit") - F("credit")), ZERO)
    )["v"]
    git = lines.filter(account_id__in=git_accounts).aggregate(
        v=Coalesce(Sum(F("debit") - F("credit")), ZERO)
    )["v"]
    pending, pending_value, pending_transit = _unposted_stock_value(organization_id)
    by_branch_stock = {
        r["warehouse__branch__code"]: r["v"]
        for r in movements.values("warehouse__branch__code").annotate(
            v=Coalesce(Sum("value"), ZERO)
        )
    }
    by_branch_gl = {
        r["branch__code"]: r["v"]
        for r in lines.filter(account_id__in=inv_accounts)
        .values("branch__code")
        .annotate(v=Coalesce(Sum(F("debit") - F("credit")), ZERO))
    }
    branches = []
    for code in sorted(set(by_branch_stock) | set(by_branch_gl), key=lambda c: c or ""):
        stock, ledger = by_branch_stock.get(code, ZERO), by_branch_gl.get(code, ZERO)
        branches.append({
            "branch": code or "",
            "stock_ledger": s(stock),
            "general_ledger": s(ledger),
            "difference": s(ledger - stock),
        })  # fmt: skip
    difference = inv + pending_value - stock_value
    transit_difference = git + pending_transit - transit_value
    return {
        "stock_ledger_value": s(stock_value),
        "average_cost_value": s(cost_value),
        "general_ledger_inventory": s(inv),
        "unposted_events": pending,
        "unposted_value": s(pending_value),
        "difference": s(difference),
        "in_transit_stock": s(transit_value),
        "general_ledger_in_transit": s(git),
        "in_transit_difference": s(transit_difference),
        "branches": branches,
        "reconciled": not q_ledger(difference)
        and not q_ledger(transit_difference)
        and q_ledger(stock_value) == q_ledger(cost_value),
    }


def _journal_sum(
    organization_id: Any, kinds: list[str], date_from: datetime.date, date_to: datetime.date,
    q: Q, sign: int,
) -> Decimal:  # fmt: skip
    total = (
        posted_lines(organization_id)
        .filter(entry__source_type__in=kinds, entry__date__gte=date_from, entry__date__lte=date_to)
        .filter(q)
        .aggregate(v=Coalesce(Sum(F("debit") - F("credit")), ZERO))["v"]
    )
    return sign * total


def _unposted(
    organization_id: Any, kinds: list[str], lo: datetime.datetime, hi: datetime.datetime
) -> int:
    return PostingEvent.objects.filter(
        organization_id=organization_id,
        kind__in=kinds,
        status__in=[EventStatus.PENDING, EventStatus.FAILED],
        occurred_at__gte=lo,
        occurred_at__lt=hi,
    ).count()


def source_reconciliation(
    organization_id: Any, *, date_from: datetime.date, date_to: datetime.date
) -> dict[str, Any]:
    """Business records against what the ledger shows for them, for a date range."""
    from apps.inventory.models import StockMovement
    from apps.payments.models import OnlinePayment, PaymentRefund, PaymentStatus, RefundStatus
    from apps.sales.models import PaymentMethod, Sale, SalePayment, SaleReturn, SaleStatus

    lo, hi = day_bounds(date_from, date_to)
    cash_bank = Q(account__category=AccountCategory.CASH_BANK)
    income = Q(account__type=AccountType.INCOME)
    cogs = Q(account_id__in=_mapped_accounts(organization_id, MappingKey.COGS))
    inventory = Q(account_id__in=_mapped_accounts(organization_id, MappingKey.INVENTORY))
    delivery_income = Q(
        account_id__in=_mapped_accounts(organization_id, MappingKey.DELIVERY_INCOME)
    )
    org = {"organization_id": organization_id}
    sales = Sale.objects.filter(
        **org, status=SaleStatus.COMPLETED, completed_at__gte=lo, completed_at__lt=hi
    ).aggregate(total=Coalesce(Sum("total"), ZERO))["total"]
    on_account = PaymentMethod.ON_ACCOUNT
    returns = SaleReturn.objects.filter(**org, created_at__gte=lo, created_at__lt=hi)
    refunds = returns.exclude(refund_method=on_account).aggregate(
        t=Coalesce(Sum("refund_total"), ZERO)
    )["t"]
    credited = returns.filter(refund_method=on_account).aggregate(
        t=Coalesce(Sum("refund_total"), ZERO)
    )["t"]
    till_charged = SalePayment.objects.filter(
        sale__organization_id=organization_id, sale__status=SaleStatus.COMPLETED,
        sale__completed_at__gte=lo, sale__completed_at__lt=hi, method=on_account,
    ).aggregate(t=Coalesce(Sum("amount"), ZERO))["t"]  # fmt: skip
    online_in = OnlinePayment.objects.filter(
        **org, status=PaymentStatus.SUCCEEDED, succeeded_at__gte=lo, succeeded_at__lt=hi
    ).aggregate(t=Coalesce(Sum("amount"), ZERO))["t"]
    online_out = PaymentRefund.objects.filter(
        **org, status=RefundStatus.SUCCEEDED, completed_at__gte=lo, completed_at__lt=hi
    ).aggregate(t=Coalesce(Sum("amount"), ZERO))["t"]
    moves = StockMovement.objects.filter(**org, posted_at__gte=lo, posted_at__lt=hi)
    issued = -moves.filter(movement_type__in=["sales_issue", "customer_return"]).aggregate(
        v=Coalesce(Sum("value"), ZERO)
    )["v"]
    stock_change = moves.aggregate(v=Coalesce(Sum("value"), ZERO))["v"]
    fees = _delivery_fees(organization_id, lo, hi)
    from apps.orders.models import SalesInvoice

    invoiced = SalesInvoice.objects.filter(**org, date__gte=date_from, date__lte=date_to).aggregate(
        t=Coalesce(Sum("total"), ZERO)
    )["t"]
    receivable = Q(account_id__in=_mapped_accounts(organization_id, MappingKey.ACCOUNTS_RECEIVABLE))
    from apps.orders.models import SalesCreditNote

    credit_notes = SalesCreditNote.objects.filter(
        **org, date__gte=date_from, date__lte=date_to
    ).aggregate(t=Coalesce(Sum("total"), ZERO))["t"]

    from apps.returns.models import ReturnRequest

    online_returned = ReturnRequest.objects.filter(
        **org, refunded_at__gte=lo, refunded_at__lt=hi
    ).aggregate(t=Coalesce(Sum("total"), ZERO))["t"]

    def row(name: str, source: Decimal, ledger: Decimal, kinds: list[str]) -> dict[str, Any]:
        return {
            "name": name,
            "source": s(source),
            "ledger": s(ledger),
            "difference": s(ledger - source),
            "unposted_events": _unposted(organization_id, kinds, lo, hi),
        }

    a, b = date_from, date_to
    rows = [
        row("Till sales after discounts", sales,
            _journal_sum(organization_id, ["pos_sale"], a, b, income, -1), ["pos_sale"]),
        row("Till payments taken", sales - till_charged,
            _journal_sum(organization_id, ["pos_sale"], a, b, cash_bank, 1), ["pos_sale"]),
        row("Till refunds paid", refunds,
            _journal_sum(organization_id, ["sale_return"], a, b, cash_bank, -1),
            ["sale_return"]),
        row("Online payments received", online_in,
            _journal_sum(organization_id, ["online_payment"], a, b, cash_bank, 1),
            ["online_payment"]),
        row("Online refunds paid", online_out,
            _journal_sum(organization_id, ["online_refund"], a, b, cash_bank, -1),
            ["online_refund"]),
        row("Delivery charges earned", fees,
            _journal_sum(organization_id, ["delivery", "pickup"], a, b, delivery_income, -1),
            ["delivery", "pickup"]),
        row("Till sales on account, less returns", till_charged - credited,
            _journal_sum(organization_id, ["pos_sale", "sale_return"], a, b, receivable, 1),
            ["pos_sale", "sale_return"]),
        row("Sales invoiced on account", invoiced,
            _journal_sum(organization_id, ["sales_invoice"], a, b, receivable, 1),
            ["sales_invoice"]),
        row("Credit notes on account", credit_notes,
            _journal_sum(organization_id, ["credit_note"], a, b, receivable, -1),
            ["credit_note"]),
        row("Online returns taken back", online_returned,
            _journal_sum(organization_id, ["online_return"], a, b, receivable, -1),
            ["online_return"]),
        row("Cost of goods sold", issued,
            _journal_sum(organization_id, ["stock"], a, b, cogs, 1), ["stock"]),
        row("Inventory value change", stock_change,
            _journal_sum(organization_id, ["stock"], a, b, inventory, 1), ["stock"]),
    ]  # fmt: skip
    return {
        "date_from": date_from.isoformat(),
        "date_to": date_to.isoformat(),
        "rows": rows,
        "reconciled": all(not Decimal(r["difference"]) for r in rows),
    }


def _delivery_fees(organization_id: Any, lo: datetime.datetime, hi: datetime.datetime) -> Decimal:
    """Delivery charges of orders whose first delivery (or collection) fell in range."""
    from apps.delivery.models import Delivery, DeliveryStatus
    from apps.shop.models import FulfilmentMethod, OnlineOrder

    total = ZERO
    first_by_order: dict[Any, datetime.datetime] = {}
    for d in Delivery.objects.filter(
        order__organization_id=organization_id, status=DeliveryStatus.DELIVERED
    ).values("order_id", "delivered_at"):
        current = first_by_order.get(d["order_id"])
        if d["delivered_at"] and (current is None or d["delivered_at"] < current):
            first_by_order[d["order_id"]] = d["delivered_at"]
    in_range = [o for o, at in first_by_order.items() if lo <= at < hi]
    total += OnlineOrder.objects.filter(pk__in=in_range).aggregate(
        t=Coalesce(Sum("delivery_fee"), ZERO)
    )["t"]
    total += OnlineOrder.objects.filter(
        organization_id=organization_id,
        fulfilment_method=FulfilmentMethod.PICKUP,
        fulfilled_at__gte=lo,
        fulfilled_at__lt=hi,
    ).aggregate(t=Coalesce(Sum("delivery_fee"), ZERO))["t"]
    return total
