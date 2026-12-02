"""The posting service: the only code that writes posted journals (ADR-0011).

``post_journal`` validates and posts one balanced journal in one transaction. The
database checks the same rules again when the journal's status changes to posted
(migration 0002), and refuses any later change.
"""

from __future__ import annotations

import datetime
from collections import OrderedDict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import APIException

from apps.access.services import has_permission
from apps.organizations.models import Organization
from apps.organizations.numbering import next_number

from .models import (
    Account,
    AccountMapping,
    JournalEntry,
    JournalKind,
    JournalLine,
    JournalStatus,
    Period,
    PeriodStatus,
)

ZERO = Decimal(0)
PLACES = Decimal("0.0001")


class AccountingError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "accounting_error"
    default_detail = "This accounting change is not allowed."

    def __init__(self, detail: str, code: str | None = None) -> None:
        super().__init__(detail, code or self.default_code)


class AccountingConflict(AccountingError):
    status_code = status.HTTP_409_CONFLICT  # type: ignore[assignment]
    default_code = "accounting_conflict"


def q_ledger(value: Decimal) -> Decimal:
    return Decimal(value).quantize(PLACES)


def local_date(moment: datetime.datetime) -> datetime.date:
    return moment.astimezone(ZoneInfo(settings.BUSINESS_TIME_ZONE)).date()


def business_today() -> datetime.date:
    return local_date(timezone.now())


def day_bounds(start: datetime.date, end: datetime.date) -> tuple[datetime.datetime, ...]:
    """UTC instants for the start of ``start`` and the end of ``end``, business time."""
    tz = ZoneInfo(settings.BUSINESS_TIME_ZONE)
    lo = datetime.datetime.combine(start, datetime.time.min, tzinfo=tz)
    hi = datetime.datetime.combine(end + datetime.timedelta(days=1), datetime.time.min, tzinfo=tz)
    return lo, hi


@dataclass(frozen=True)
class Line:
    """One side of a journal. Build with :func:`signed` to get the side right."""

    account: Account
    debit: Decimal = ZERO
    credit: Decimal = ZERO
    description: str = ""
    branch_id: Any = None
    customer_id: Any = None
    supplier_id: Any = None
    reference: str = ""
    party_name: str = ""
    due_date: datetime.date | None = None

    @property
    def amount(self) -> Decimal:
        return self.debit - self.credit


def signed(account: Account, amount: Decimal, **dims: Any) -> Line:
    """A line for ``amount``: positive is a debit, negative a credit."""
    amount = q_ledger(amount)
    if amount >= 0:
        return Line(account, debit=amount, **dims)
    return Line(account, credit=-amount, **dims)


def merge(lines: Iterable[Line]) -> list[Line]:
    """Net lines with the same account and dimensions; drop the ones that cancel."""
    totals: OrderedDict[tuple[Any, ...], tuple[Line, Decimal]] = OrderedDict()
    for line in lines:
        key = (
            line.account.pk,
            line.description,
            line.branch_id,
            line.customer_id,
            line.supplier_id,
            line.reference,
            line.party_name,
            line.due_date,
        )
        first, total = totals.get(key, (line, ZERO))
        totals[key] = (first, total + line.amount)
    out = []
    for first, total in totals.values():
        total = q_ledger(total)
        if total:
            out.append(signed(first.account, total, **_dims(first)))
    return out


def _dims(line: Line) -> dict[str, Any]:
    return {
        "description": line.description,
        "branch_id": line.branch_id,
        "customer_id": line.customer_id,
        "supplier_id": line.supplier_id,
        "reference": line.reference,
        "party_name": line.party_name,
        "due_date": line.due_date,
    }


def flip(line: Line) -> Line:
    return replace(line, debit=line.credit, credit=line.debit)


# --- Periods and mappings ----------------------------------------------------------


def period_for(organization_id: Any, date: datetime.date, *, lock: bool = False) -> Period:
    qs = Period.objects.filter(
        organization_id=organization_id, start_date__lte=date, end_date__gte=date
    )
    if lock:
        qs = qs.select_for_update()
    period = qs.first()
    if period is None:
        raise AccountingError(
            f"No accounting period covers {date:%d/%m/%Y}. Create the fiscal year first.",
            "no_period",
        )
    return period


def check_period(period: Period, *, user: Any = None, allow_closed: bool = False) -> None:
    """Open periods take postings. Closed ones only from someone with
    ``accounting.lock_period`` who chose to post there; locked ones from nobody."""
    if period.status == PeriodStatus.OPEN:
        return
    if period.status == PeriodStatus.LOCKED:
        raise AccountingConflict(f"{period.name} is locked. Nothing can be posted to it.",
                                 "period_locked")  # fmt: skip
    if allow_closed and user is not None and has_permission(user, "accounting.lock_period"):
        return
    raise AccountingConflict(
        f"{period.name} is closed. Only someone who may close periods can post to it.",
        "period_closed",
    )


class Mapper:
    """The account mapped to each key on one date (cached for one journal)."""

    def __init__(self, organization_id: Any, date: datetime.date) -> None:
        self.organization_id = organization_id
        self.date = date
        self._cache: dict[str, Account] = {}

    def __call__(self, key: str) -> Account:
        if key not in self._cache:
            mapping = (
                AccountMapping.objects.filter(
                    organization_id=self.organization_id, key=key, effective_from__lte=self.date
                )
                .select_related("account")
                .order_by("-effective_from")
                .first()
            )
            if mapping is None:
                raise AccountingError(
                    f"No account is set for “{key.replace('_', ' ')}”. Add a mapping.",
                    "mapping_missing",
                )
            self._cache[key] = mapping.account
        return self._cache[key]


# --- Posting -----------------------------------------------------------------------


def validate_lines(organization_id: Any, lines: Sequence[Line], *, manual: bool = False) -> None:
    if len(lines) < 2:
        raise AccountingError("A journal needs at least two lines.", "too_few_lines")
    debit = sum((ln.debit for ln in lines), ZERO)
    credit = sum((ln.credit for ln in lines), ZERO)
    for line in lines:
        if line.debit < 0 or line.credit < 0 or (line.debit > 0) == (line.credit > 0):
            raise AccountingError(
                "Each line is either a debit or a credit, greater than zero.", "invalid_line"
            )
        account = line.account
        if str(account.organization_id) != str(organization_id):
            raise AccountingError("An account belongs to another organization.", "invalid_account")
        if not account.is_active:
            raise AccountingError(f"Account {account.code} is inactive.", "inactive_account")
        if manual and account.is_control:
            raise AccountingError(
                f"{account.code} {account.name} is a control account. It is posted only from "
                "the documents it controls.",
                "control_account",
            )
    if q_ledger(debit) != q_ledger(credit):
        raise AccountingError(
            f"Debits ({q_ledger(debit)}) and credits ({q_ledger(credit)}) do not balance.",
            "unbalanced",
        )


def write_lines(entry: JournalEntry, lines: Sequence[Line]) -> None:
    JournalLine.objects.bulk_create(
        JournalLine(
            entry=entry,
            line_no=index,
            account=line.account,
            debit=q_ledger(line.debit),
            credit=q_ledger(line.credit),
            description=line.description[:300],
            branch_id=line.branch_id,
            customer_id=line.customer_id,
            supplier_id=line.supplier_id,
            reference=line.reference[:60],
            party_name=line.party_name[:200],
            due_date=line.due_date,
        )
        for index, line in enumerate(lines, start=1)
    )


def post_journal(
    *,
    organization_id: Any,
    date: datetime.date,
    lines: Sequence[Line],
    memo: str,
    kind: str,
    user: Any = None,
    source: tuple[str, str, str] = ("", "", ""),
    reversal_of: JournalEntry | None = None,
    allow_closed: bool = False,
) -> JournalEntry:
    """Post a balanced journal. Raises ``AccountingError``; ``already_posted`` (409)
    if a journal for the same source event exists."""
    validate_lines(organization_id, lines, manual=kind == JournalKind.MANUAL)
    currency = Organization.objects.values_list("currency", flat=True).get(pk=organization_id)
    source_type, source_id, source_number = source
    try:
        with transaction.atomic():
            # Locking the period row serialises posting with closing and locking.
            period = period_for(organization_id, date, lock=True)
            check_period(period, user=user, allow_closed=allow_closed)
            entry = JournalEntry.objects.create(
                organization_id=organization_id,
                date=date,
                period=period,
                kind=kind,
                status=JournalStatus.DRAFT,
                source_type=source_type,
                source_id=source_id,
                source_number=source_number[:60],
                memo=memo[:300],
                currency=currency,
                reversal_of=reversal_of,
                created_by=user if getattr(user, "is_authenticated", False) else None,
            )
            write_lines(entry, lines)
            _mark_posted(entry, lines, user)
    except IntegrityError as exc:
        if (
            source_type
            and JournalEntry.objects.filter(
                organization_id=organization_id, source_type=source_type, source_id=source_id
            ).exists()
        ):
            raise AccountingConflict(
                "A journal was already posted for this event.", "already_posted"
            ) from exc
        if reversal_of is not None:
            raise AccountingConflict(
                "This journal was already reversed.", "already_reversed"
            ) from exc
        raise
    return entry


def _mark_posted(entry: JournalEntry, lines: Sequence[Line], user: Any) -> None:
    entry.number = next_number(entry.organization_id, "JV")
    entry.total = q_ledger(sum((ln.debit for ln in lines), ZERO))
    entry.status = JournalStatus.POSTED
    entry.posted_by = user if getattr(user, "is_authenticated", False) else None
    entry.posted_at = timezone.now()
    entry.save(update_fields=["number", "total", "status", "posted_by", "posted_at", "updated_at"])


def post_draft(entry: JournalEntry, *, user: Any, allow_closed: bool = False) -> JournalEntry:
    """Post a manual draft as it stands."""
    with transaction.atomic():
        entry = JournalEntry.objects.select_for_update().get(pk=entry.pk)
        if entry.status != JournalStatus.DRAFT:
            raise AccountingConflict("This journal is already posted.", "already_posted")
        lines = [
            Line(
                ln.account,
                ln.debit,
                ln.credit,
                ln.description,
                ln.branch_id,
                ln.customer_id,
                ln.supplier_id,
                ln.reference,
                ln.party_name,
                ln.due_date,
            )
            for ln in entry.lines.select_related("account")
        ]
        validate_lines(entry.organization_id, lines, manual=entry.kind == JournalKind.MANUAL)
        period = period_for(entry.organization_id, entry.date, lock=True)
        check_period(period, user=user, allow_closed=allow_closed)
        if entry.period_id != period.pk:
            entry.period = period
            entry.save(update_fields=["period", "updated_at"])
        _mark_posted(entry, lines, user)
    return entry


def lines_of(entry: JournalEntry) -> list[Line]:
    return [
        Line(
            ln.account,
            ln.debit,
            ln.credit,
            ln.description,
            ln.branch_id,
            ln.customer_id,
            ln.supplier_id,
            ln.reference,
            ln.party_name,
            ln.due_date,
        )
        for ln in entry.lines.select_related("account")
    ]


def reverse(
    entry: JournalEntry,
    *,
    user: Any,
    date: datetime.date,
    memo: str,
    source: tuple[str, str, str] | None = None,
    allow_closed: bool = False,
) -> JournalEntry:
    """Post the mirror image of ``entry``. The original stays exactly as it was."""
    if entry.status != JournalStatus.POSTED:
        raise AccountingError("Only posted journals can be reversed.", "not_posted")
    if entry.kind == JournalKind.REVERSAL or entry.reversal_of_id:
        raise AccountingError("A reversal cannot itself be reversed.", "is_reversal")
    if JournalEntry.objects.filter(reversal_of=entry).exists():
        raise AccountingConflict("This journal was already reversed.", "already_reversed")
    return post_journal(
        organization_id=entry.organization_id,
        date=date,
        lines=[flip(ln) for ln in lines_of(entry)],
        memo=memo,
        kind=JournalKind.REVERSAL,
        user=user,
        source=source or ("reversal", str(entry.pk), entry.number),
        reversal_of=entry,
        allow_closed=allow_closed,
    )
