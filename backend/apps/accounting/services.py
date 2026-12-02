"""Accounting operations people perform: fiscal years and period closing, manual
journals and reversals, expenses, supplier payments and customer receipts with
allocation, and bank statement matching. Every one of them posts through
``posting.post_journal``; none of them edits a posted journal."""

from __future__ import annotations

import calendar
import datetime
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.access.services import has_permission
from apps.core.decimals import q_money
from apps.organizations.models import Branch
from apps.organizations.numbering import next_number

from . import reports
from .models import (
    Account,
    AccountCategory,
    AccountType,
    BankStatementLine,
    CashBankAccount,
    DocumentStatus,
    EventStatus,
    Expense,
    FiscalYear,
    JournalEntry,
    JournalKind,
    JournalLine,
    JournalStatus,
    PartnerPayment,
    PaymentAllocation,
    PaymentDirection,
    Period,
    PeriodStatus,
    PostingEvent,
)
from .posting import (
    ZERO,
    AccountingConflict,
    AccountingError,
    Line,
    business_today,
    check_period,
    day_bounds,
    period_for,
    post_journal,
    q_ledger,
    reverse,
    signed,
    validate_lines,
    write_lines,
)

# --- Fiscal years and periods ------------------------------------------------------


def _add_months(day: datetime.date, months: int) -> datetime.date:
    month = day.month - 1 + months
    year = day.year + month // 12
    month = month % 12 + 1
    return day.replace(
        year=year, month=month, day=min(day.day, calendar.monthrange(year, month)[1])
    )


def create_fiscal_year(
    organization_id: Any, *, start_date: datetime.date, user: Any, name: str = ""
) -> FiscalYear:
    """A year of twelve monthly periods starting on the first of a month."""
    if start_date.day != 1:
        raise AccountingError("A fiscal year starts on the first day of a month.", "invalid_start")
    end_date = _add_months(start_date, 12) - datetime.timedelta(days=1)
    with transaction.atomic():
        overlapping = Period.objects.select_for_update().filter(
            organization_id=organization_id, start_date__lte=end_date, end_date__gte=start_date
        )
        if overlapping.exists():
            raise AccountingConflict(
                "These dates overlap an existing fiscal year.", "overlapping_year"
            )
        label = name.strip() or (
            f"FY{start_date.year}"
            if start_date.month == 1
            else f"FY{start_date.year}/{str(end_date.year)[-2:]}"
        )
        if FiscalYear.objects.filter(organization_id=organization_id, name__iexact=label).exists():
            raise AccountingConflict(f"A fiscal year called {label} exists.", "duplicate_name")
        year = FiscalYear.objects.create(
            organization_id=organization_id, name=label, start_date=start_date, end_date=end_date
        )
        for number in range(1, 13):
            first = _add_months(start_date, number - 1)
            last = _add_months(start_date, number) - datetime.timedelta(days=1)
            Period.objects.create(
                organization_id=organization_id,
                fiscal_year=year,
                number=number,
                name=first.strftime("%b %Y"),
                start_date=first,
                end_date=last,
            )
    return year


def unposted_in(period: Period) -> dict[str, int]:
    """What still has to be posted (or resolved) before the period can close."""
    lo, hi = day_bounds(period.start_date, period.end_date)
    events = PostingEvent.objects.filter(
        organization_id=period.organization_id,
        status__in=[EventStatus.PENDING, EventStatus.FAILED],
    ).filter(
        Q(post_on__isnull=True, occurred_at__gte=lo, occurred_at__lt=hi)
        | Q(post_on__gte=period.start_date, post_on__lte=period.end_date)
    )
    drafts = JournalEntry.objects.filter(
        organization_id=period.organization_id,
        status=JournalStatus.DRAFT,
        date__gte=period.start_date,
        date__lte=period.end_date,
    )
    return {"events": events.count(), "drafts": drafts.count()}


def _locked_period(period: Period) -> Period:
    return Period.objects.select_for_update().get(pk=period.pk)


def close_period(period: Period, *, user: Any) -> Period:
    with transaction.atomic():
        period = _locked_period(period)
        if period.status != PeriodStatus.OPEN:
            raise AccountingConflict(f"{period.name} is not open.", "not_open")
        pending = unposted_in(period)
        if pending["events"] or pending["drafts"]:
            raise AccountingConflict(
                f"{period.name} still has {pending['events']} event(s) to post and "
                f"{pending['drafts']} draft journal(s). Post or resolve them first.",
                "period_has_unposted",
            )
        period.status = PeriodStatus.CLOSED
        period.closed_by, period.closed_at = user, timezone.now()
        period.save(update_fields=["status", "closed_by", "closed_at", "updated_at"])
    return period


def reopen_period(period: Period, *, user: Any) -> Period:
    with transaction.atomic():
        period = _locked_period(period)
        if period.status != PeriodStatus.CLOSED:
            raise AccountingConflict(
                "Only closed periods can be reopened. Locked periods stay locked.",
                "not_closed",
            )
        period.status = PeriodStatus.OPEN
        period.save(update_fields=["status", "updated_at"])
    return period


def lock_period(period: Period, *, user: Any) -> Period:
    """Locking is final. Earlier periods must already be closed or locked."""
    with transaction.atomic():
        period = _locked_period(period)
        if period.status != PeriodStatus.CLOSED:
            raise AccountingConflict("Close the period before locking it.", "not_closed")
        if Period.objects.filter(
            organization_id=period.organization_id,
            start_date__lt=period.start_date,
            status=PeriodStatus.OPEN,
        ).exists():
            raise AccountingConflict("Close the earlier periods first.", "earlier_period_open")
        period.status = PeriodStatus.LOCKED
        period.locked_by, period.locked_at = user, timezone.now()
        period.save(update_fields=["status", "locked_by", "locked_at", "updated_at"])
    return period


# --- Manual journals ---------------------------------------------------------------


@dataclass
class ManualLine:
    account: Account
    debit: Decimal = ZERO
    credit: Decimal = ZERO
    description: str = ""
    branch: Branch | None = None


def _manual_lines(lines: Sequence[ManualLine]) -> list[Line]:
    out = []
    for item in lines:
        out.append(
            Line(
                item.account,
                q_ledger(item.debit or ZERO),
                q_ledger(item.credit or ZERO),
                item.description.strip(),
                item.branch.pk if item.branch else None,
            )
        )
    return out


def save_draft(
    organization_id: Any, *, date: datetime.date, memo: str, lines: Sequence[ManualLine],
    user: Any, entry: JournalEntry | None = None,
) -> JournalEntry:  # fmt: skip
    """Create or replace a manual draft. Drafts may be unbalanced; posting checks."""
    if not memo.strip():
        raise AccountingError("Describe what the journal is for.", "memo_required")
    built = _manual_lines(lines)
    for line in built:
        if line.debit < 0 or line.credit < 0 or (line.debit > 0) == (line.credit > 0):
            raise AccountingError(
                "Each line is either a debit or a credit, greater than zero.", "invalid_line"
            )
        if str(line.account.organization_id) != str(organization_id):
            raise AccountingError("An account belongs to another organization.", "invalid_account")
        if line.account.is_control:
            raise AccountingError(
                f"{line.account.code} {line.account.name} is a control account. It is posted "
                "only from the documents it controls.",
                "control_account",
            )
    with transaction.atomic():
        period = period_for(organization_id, date)
        if entry is None:
            entry = JournalEntry.objects.create(
                organization_id=organization_id,
                date=date,
                period=period,
                kind=JournalKind.MANUAL,
                memo=memo.strip()[:300],
                currency=_currency(organization_id),
                created_by=user,
            )
        else:
            entry = JournalEntry.objects.select_for_update().get(pk=entry.pk)
            if entry.status != JournalStatus.DRAFT or entry.kind != JournalKind.MANUAL:
                raise AccountingConflict("Only manual drafts can be changed.", "not_draft")
            entry.date, entry.period, entry.memo = date, period, memo.strip()[:300]
            entry.save(update_fields=["date", "period", "memo", "updated_at"])
            entry.lines.all().delete()
        write_lines(entry, built)
    return entry


def _currency(organization_id: Any) -> str:
    from apps.organizations.models import Organization

    return Organization.objects.values_list("currency", flat=True).get(pk=organization_id)


def delete_draft(entry: JournalEntry) -> None:
    with transaction.atomic():
        entry = JournalEntry.objects.select_for_update().get(pk=entry.pk)
        if entry.status != JournalStatus.DRAFT:
            raise AccountingConflict("Posted journals cannot be deleted.", "posted")
        entry.lines.all().delete()
        entry.delete()


def reverse_manual(
    entry: JournalEntry, *, user: Any, date: datetime.date | None, reason: str
) -> JournalEntry:
    """Reverse a manual journal. Journals from business documents are corrected with
    those documents (a return, a cancelled bill, a voided payment), so the sub-ledgers
    and the general ledger keep agreeing."""
    if not reason.strip():
        raise AccountingError("Give a reason for the reversal.", "reason_required")
    if entry.kind != JournalKind.MANUAL:
        raise AccountingError(
            "Only manual journals are reversed here. Correct the business document instead.",
            "not_manual",
        )
    return reverse(
        entry,
        user=user,
        date=date or business_today(),
        memo=f"Reversal of {entry.number}: {reason.strip()}",
        allow_closed=has_permission(user, "accounting.lock_period"),
    )


# --- Expenses ----------------------------------------------------------------------

EXPENSE_CATEGORIES = {
    AccountCategory.EXPENSE,
    AccountCategory.COST_OF_SALES,
    AccountCategory.CURRENT_ASSET,
    AccountCategory.FIXED_ASSET,
}


def _cash_bank(cash_bank: CashBankAccount, organization_id: Any) -> CashBankAccount:
    if str(cash_bank.organization_id) != str(organization_id) or not cash_bank.is_active:
        raise AccountingError("Choose an active cash or bank account.", "invalid_cash_bank")
    return cash_bank


def create_expense(
    organization_id: Any, *, date: datetime.date, account: Account, paid_from: CashBankAccount,
    amount: Decimal, description: str, user: Any, branch: Branch | None = None,
    supplier: Any = None, reference: str = "",
) -> Expense:  # fmt: skip
    if amount <= 0:
        raise AccountingError("Enter an amount greater than zero.", "invalid_amount")
    if not description.strip():
        raise AccountingError("Describe the expense.", "description_required")
    if account.category not in EXPENSE_CATEGORIES or account.is_control:
        raise AccountingError(
            "Choose an expense account (or a non-control asset account).", "invalid_account"
        )
    _cash_bank(paid_from, organization_id)
    amount = q_money(amount)
    branch_id = branch.pk if branch else paid_from.branch_id
    with transaction.atomic():
        expense = Expense.objects.create(
            organization_id=organization_id,
            number=next_number(organization_id, "EXP"),
            date=date,
            branch_id=branch_id,
            account=account,
            paid_from=paid_from,
            supplier=supplier,
            amount=amount,
            description=description.strip()[:300],
            reference=reference.strip()[:60],
            created_by=user,
        )
        lines = [
            signed(account, amount, branch_id=branch_id, description=expense.description),
            signed(paid_from.account, -amount, branch_id=branch_id, reference=expense.reference),
        ]
        expense.journal = post_journal(
            organization_id=organization_id,
            date=date,
            lines=lines,
            memo=f"Expense {expense.number}: {expense.description}",
            kind=JournalKind.DOCUMENT,
            user=user,
            source=("expense", str(expense.pk), expense.number),
        )
        expense.save(update_fields=["journal", "updated_at"])
    return expense


def void_expense(expense: Expense, *, user: Any, reason: str) -> Expense:
    if not reason.strip():
        raise AccountingError("Give a reason.", "reason_required")
    with transaction.atomic():
        expense = Expense.objects.select_for_update().get(pk=expense.pk)
        if expense.status != DocumentStatus.POSTED or expense.journal is None:
            raise AccountingConflict("This expense was already voided.", "already_voided")
        expense.void_journal = reverse(
            expense.journal,
            user=user,
            date=business_today(),
            memo=f"Voided expense {expense.number}: {reason.strip()}",
            source=("expense_void", str(expense.pk), expense.number),
            allow_closed=has_permission(user, "accounting.lock_period"),
        )
        expense.status = DocumentStatus.VOIDED
        expense.void_reason = reason.strip()[:200]
        expense.save(update_fields=["void_journal", "status", "void_reason", "updated_at"])
    return expense


# --- Supplier payments and customer receipts ---------------------------------------


@dataclass
class AllocationInput:
    reference: str
    amount: Decimal


def create_partner_payment(
    organization_id: Any, *, direction: str, date: datetime.date, cash_bank: CashBankAccount,
    amount: Decimal, user: Any, supplier: Any = None, customer: Any = None,
    allocations: Sequence[AllocationInput] = (), reference: str = "", note: str = "",
) -> PartnerPayment:  # fmt: skip
    """Pay a supplier or receive from a customer, settling open items. What is not
    allocated stays on the party's account under the payment's own number."""
    if direction not in PaymentDirection.values:
        raise AccountingError("Choose a payment or a receipt.", "invalid_direction")
    supplier_side = direction == PaymentDirection.SUPPLIER_PAYMENT
    party = supplier if supplier_side else customer
    if party is None or str(party.organization_id) != str(organization_id):
        raise AccountingError(
            "Choose the supplier." if supplier_side else "Choose the customer.", "party_required"
        )
    if amount <= 0:
        raise AccountingError("Enter an amount greater than zero.", "invalid_amount")
    _cash_bank(cash_bank, organization_id)
    amount = q_money(amount)
    allocs = [AllocationInput(a.reference.strip(), q_money(a.amount)) for a in allocations]
    if len({a.reference for a in allocs}) != len(allocs):
        raise AccountingError("Each document can be allocated once.", "duplicate_allocation")
    if any(a.amount <= 0 or not a.reference for a in allocs):
        raise AccountingError("Allocations need a document and an amount.", "invalid_allocation")
    allocated = sum((a.amount for a in allocs), ZERO)
    if allocated > amount:
        raise AccountingError("Allocations add up to more than the payment.", "over_allocated")
    side = "payable" if supplier_side else "receivable"
    with transaction.atomic():
        # Serialise payments for one party so two cannot settle the same item twice.
        type(party).objects.select_for_update().get(pk=party.pk)
        items = {
            item["reference"]: item
            for item in reports.open_items(organization_id, side, party_id=party.pk)
        }
        for alloc in allocs:
            item = items.get(alloc.reference)
            if item is None or Decimal(item["balance"]) <= 0:
                raise AccountingError(
                    f"{alloc.reference} has nothing left to settle.", "nothing_to_settle"
                )
            if alloc.amount > Decimal(item["balance"]):
                raise AccountingError(
                    f"{alloc.reference} has only {item['balance']} left to settle.",
                    "over_allocated",
                )
        prefix = "PAY" if supplier_side else "RCT"
        payment = PartnerPayment.objects.create(
            organization_id=organization_id,
            number=next_number(organization_id, prefix),
            direction=direction,
            supplier=supplier if supplier_side else None,
            customer=customer if not supplier_side else None,
            date=date,
            cash_bank=cash_bank,
            amount=amount,
            unallocated=amount - allocated,
            reference=reference.strip()[:60],
            note=note.strip()[:300],
            created_by=user,
        )
        PaymentAllocation.objects.bulk_create(
            PaymentAllocation(payment=payment, reference=a.reference, amount=a.amount)
            for a in allocs
        )
        control = _control_account(organization_id, side, date)
        sign = 1 if supplier_side else -1  # payable is debited, receivable credited
        party_dims = ({"supplier_id": party.pk} if supplier_side else {"customer_id": party.pk}) | {
            "party_name": party.name
        }
        lines = [
            signed(control, sign * a.amount, reference=a.reference, **party_dims) for a in allocs
        ]
        if payment.unallocated:
            lines.append(
                signed(
                    control,
                    sign * payment.unallocated,
                    reference=payment.number,
                    description="On account",
                    **party_dims,
                )
            )
        lines.append(
            signed(
                cash_bank.account,
                -sign * amount,
                branch_id=cash_bank.branch_id,
                reference=payment.reference,
                description=f"{payment.number} {party.name}",
            )
        )
        payment.journal = post_journal(
            organization_id=organization_id,
            date=date,
            lines=lines,
            memo=f"{'Payment to' if supplier_side else 'Receipt from'} {party.name} "
            f"({payment.number})",
            kind=JournalKind.DOCUMENT,
            user=user,
            source=("partner_payment", str(payment.pk), payment.number),
        )
        payment.save(update_fields=["journal", "updated_at"])
    return payment


def _control_account(organization_id: Any, side: str, date: datetime.date) -> Account:
    from .models import MappingKey
    from .posting import Mapper

    key = MappingKey.ACCOUNTS_PAYABLE if side == "payable" else MappingKey.ACCOUNTS_RECEIVABLE
    return Mapper(organization_id, date)(key)


def void_partner_payment(payment: PartnerPayment, *, user: Any, reason: str) -> PartnerPayment:
    if not reason.strip():
        raise AccountingError("Give a reason.", "reason_required")
    with transaction.atomic():
        payment = PartnerPayment.objects.select_for_update().get(pk=payment.pk)
        if payment.status != DocumentStatus.POSTED or payment.journal is None:
            raise AccountingConflict("This payment was already voided.", "already_voided")
        payment.void_journal = reverse(
            payment.journal,
            user=user,
            date=business_today(),
            memo=f"Voided {payment.number}: {reason.strip()}",
            source=("partner_payment_void", str(payment.pk), payment.number),
            allow_closed=has_permission(user, "accounting.lock_period"),
        )
        payment.status = DocumentStatus.VOIDED
        payment.void_reason = reason.strip()[:200]
        payment.save(update_fields=["void_journal", "status", "void_reason", "updated_at"])
    return payment


# --- Bank reconciliation -----------------------------------------------------------


@dataclass
class StatementLineInput:
    date: datetime.date
    description: str
    amount: Decimal
    reference: str = ""


def add_statement_lines(
    cash_bank: CashBankAccount, *, lines: Sequence[StatementLineInput], user: Any
) -> list[BankStatementLine]:
    if not lines:
        raise AccountingError("Add at least one statement line.", "no_lines")
    rows = []
    for item in lines:
        if not item.amount:
            raise AccountingError("Statement lines cannot be zero.", "invalid_amount")
        if not item.description.strip():
            raise AccountingError("Each line needs a description.", "description_required")
        rows.append(
            BankStatementLine(
                organization_id=cash_bank.organization_id,
                cash_bank=cash_bank,
                date=item.date,
                description=item.description.strip()[:200],
                reference=item.reference.strip()[:60],
                amount=q_money(item.amount),
                created_by=user,
            )
        )
    with transaction.atomic():
        return BankStatementLine.objects.bulk_create(rows)


def match_statement_line(
    statement_line: BankStatementLine, journal_line: JournalLine, *, user: Any
) -> BankStatementLine:
    with transaction.atomic():
        statement_line = BankStatementLine.objects.select_for_update().get(pk=statement_line.pk)
        if statement_line.matched_line_id:
            raise AccountingConflict("This statement line is already matched.", "already_matched")
        entry = journal_line.entry
        if (
            entry.status != JournalStatus.POSTED
            or str(entry.organization_id) != str(statement_line.organization_id)
            or journal_line.account_id != statement_line.cash_bank.account_id
        ):
            raise AccountingError("Match to a posted ledger line on this account.", "invalid_match")
        if q_money(journal_line.debit - journal_line.credit) != statement_line.amount:
            raise AccountingError("The amounts are different.", "amount_mismatch")
        if BankStatementLine.objects.filter(matched_line=journal_line).exists():
            raise AccountingConflict("That ledger line is already matched.", "already_matched")
        statement_line.matched_line = journal_line
        statement_line.matched_by, statement_line.matched_at = user, timezone.now()
        statement_line.save(
            update_fields=["matched_line", "matched_by", "matched_at", "updated_at"]
        )
    return statement_line


def unmatch_statement_line(statement_line: BankStatementLine, *, user: Any) -> BankStatementLine:
    with transaction.atomic():
        statement_line = BankStatementLine.objects.select_for_update().get(pk=statement_line.pk)
        if not statement_line.matched_line_id:
            raise AccountingConflict("This statement line is not matched.", "not_matched")
        statement_line.matched_line = None
        statement_line.matched_by, statement_line.matched_at = None, None
        statement_line.save(
            update_fields=["matched_line", "matched_by", "matched_at", "updated_at"]
        )
    return statement_line


# --- Account checks ----------------------------------------------------------------


def check_account_change(account: Account, *, category: str, is_control: bool) -> None:
    """An account with posted lines keeps its type, so reports stay comparable."""
    from .models import CATEGORY_TYPE

    if account.pk and CATEGORY_TYPE[category] != account.type and account.lines.exists():
        raise AccountingConflict(
            "This account has postings, so its type cannot change. Create a new account.",
            "account_in_use",
        )


def type_for(category: str) -> str:
    from .models import CATEGORY_TYPE

    return CATEGORY_TYPE.get(category, AccountType.EXPENSE)


__all__ = ["check_period", "validate_lines"]
