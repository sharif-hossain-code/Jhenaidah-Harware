"""Register sessions: open with a float, record cash paid in and out, close with a
count. The expected cash is always recomputed from stored records:

    opening float + cash taken for sales - cash refunded + paid in - paid out

Card and bank transfer totals are reported too, so they can be matched against the
terminal batch and the bank statement.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from django.db import IntegrityError, transaction
from django.db.models import Count, Sum
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import APIException

from apps.accounting.models import EventKind
from apps.accounting.outbox import enqueue
from apps.core.decimals import q_money
from apps.organizations.numbering import next_number

from .models import CashMovement, CashMovementKind, Register, RegisterSession, SessionStatus

ZERO = Decimal("0.00")


class PosError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "pos_error"
    default_detail = "This is not allowed at the till."

    def __init__(self, detail: str, code: str | None = None) -> None:
        super().__init__(detail, code or self.default_code)


class SessionConflict(PosError):
    status_code = status.HTTP_409_CONFLICT  # type: ignore[assignment]
    default_code = "session_conflict"


def open_session(*, register: Register, user: Any, opening_float: Decimal) -> RegisterSession:
    if not register.is_active:
        raise PosError("This register is archived.", "register_inactive")
    if opening_float < 0:
        raise PosError("The opening float cannot be negative.", "invalid_amount")
    if RegisterSession.objects.filter(opened_by=user, status=SessionStatus.OPEN).exists():
        raise SessionConflict("You already have a register open. Close it first.")
    try:
        with transaction.atomic():
            return RegisterSession.objects.create(
                organization_id=register.organization_id,
                number=next_number(register.organization_id, "SES"),
                register=register,
                branch_id=register.branch_id,
                opened_by=user,
                opening_float=q_money(opening_float),
            )
    except IntegrityError as exc:
        raise SessionConflict("This register is already open.") from exc


def lock_open_session(session: RegisterSession) -> RegisterSession:
    locked = (
        RegisterSession.objects.select_for_update(of=("self",))
        .select_related("register", "register__warehouse", "branch")
        .get(pk=session.pk)
    )
    if locked.status != SessionStatus.OPEN:
        raise PosError("This register session is closed.", "session_closed")
    return locked


def record_cash_movement(
    *, session: RegisterSession, user: Any, approver: Any, kind: str, amount: Decimal, reason: str
) -> CashMovement:
    if kind not in CashMovementKind.values:
        raise PosError("Choose paid in or paid out.", "invalid_kind")
    if amount <= 0:
        raise PosError("Enter an amount greater than zero.", "invalid_amount")
    if not reason.strip():
        raise PosError("Give a reason.", "reason_required")
    with transaction.atomic():
        locked = lock_open_session(session)
        if locked.opened_by_id != user.pk:
            raise PosError(
                "Only the cashier of this session can use its drawer.", "not_your_session"
            )
        if kind == CashMovementKind.PAID_OUT and amount > summarize(locked).expected_cash:
            raise PosError("There is not that much cash in the drawer.", "not_enough_cash")
        movement = CashMovement.objects.create(
            session=locked,
            kind=kind,
            amount=q_money(amount),
            reason=reason.strip(),
            created_by=user,
            approved_by=approver,
        )
        enqueue(locked.organization_id, EventKind.CASH_MOVEMENT, movement.pk, number=locked.number)
        return movement


@dataclass
class SessionSummary:
    opening_float: Decimal = ZERO
    sales_count: int = 0
    sales_total: Decimal = ZERO
    discount_total: Decimal = ZERO
    returns_count: int = 0
    by_method: dict[str, dict[str, Decimal]] = field(default_factory=dict)
    paid_in: Decimal = ZERO
    paid_out: Decimal = ZERO
    expected_cash: Decimal = ZERO

    def as_dict(self) -> dict[str, Any]:
        return {
            "opening_float": str(self.opening_float),
            "sales_count": self.sales_count,
            "sales_total": str(self.sales_total),
            "discount_total": str(self.discount_total),
            "returns_count": self.returns_count,
            "by_method": {
                method: {k: str(v) for k, v in values.items()}
                for method, values in self.by_method.items()
            },
            "paid_in": str(self.paid_in),
            "paid_out": str(self.paid_out),
            "expected_cash": str(self.expected_cash),
        }


def summarize(session: RegisterSession) -> SessionSummary:
    """Totals for a session, computed from its sales, returns and cash movements."""
    from apps.sales.models import PaymentMethod, SalePayment, SaleReturn, SaleStatus

    out = SessionSummary(opening_float=session.opening_float)
    sales = session.sales.filter(status=SaleStatus.COMPLETED).aggregate(
        n=Count("id"), total=Sum("total"), discount=Sum("discount_total")
    )
    out.sales_count = sales["n"] or 0
    out.sales_total = sales["total"] or ZERO
    out.discount_total = sales["discount"] or ZERO
    for method in PaymentMethod.values:
        out.by_method[method] = {"taken": ZERO, "refunded": ZERO}
    for row in (
        SalePayment.objects.filter(sale__session=session, sale__status=SaleStatus.COMPLETED)
        .values("method")
        .annotate(total=Sum("amount"))
    ):
        out.by_method[row["method"]]["taken"] = row["total"]
    returns = SaleReturn.objects.filter(session=session)
    out.returns_count = returns.count()
    for row in returns.values("refund_method").annotate(total=Sum("refund_total")):
        out.by_method[row["refund_method"]]["refunded"] = row["total"]
    for row in session.cash_movements.values("kind").annotate(total=Sum("amount")):
        if row["kind"] == CashMovementKind.PAID_IN:
            out.paid_in = row["total"]
        else:
            out.paid_out = row["total"]
    for values in out.by_method.values():
        values["net"] = values["taken"] - values["refunded"]
    cash = out.by_method[PaymentMethod.CASH]
    out.expected_cash = q_money(
        out.opening_float + cash["taken"] - cash["refunded"] + out.paid_in - out.paid_out
    )
    return out


def close_session(
    *, session: RegisterSession, user: Any, counted_cash: Decimal, note: str = ""
) -> RegisterSession:
    if counted_cash < 0:
        raise PosError("The counted cash cannot be negative.", "invalid_amount")
    with transaction.atomic():
        locked = lock_open_session(session)
        expected = summarize(locked).expected_cash
        locked.status = SessionStatus.CLOSED
        locked.closed_by = user
        locked.closed_at = timezone.now()
        locked.expected_cash = expected
        locked.counted_cash = q_money(counted_cash)
        locked.difference = locked.counted_cash - expected
        locked.closing_note = note.strip()
        locked.save()
        if locked.difference:
            enqueue(
                locked.organization_id, EventKind.SESSION_CLOSE, locked.pk, number=locked.number
            )
    return locked
