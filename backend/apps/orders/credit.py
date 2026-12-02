"""Credit exposure and the credit check (ADR-0012).

Exposure is what the customer owes or has committed to:

- the receivable balance in the ledger (posted invoices less receipts; payments in
  advance and credit notes count against it),
- invoices and till sales on account not yet posted to the ledger (posting is
  asynchronous), less credit notes and till returns not yet posted, and
- confirmed sales orders not yet invoiced.

Confirming an order locks the customer row first, so two confirmations for the same
customer are checked one after the other and cannot both use the same headroom.
"""

from __future__ import annotations

import datetime
from dataclasses import asdict, dataclass
from decimal import Decimal
from typing import Any

from django.db.models import F, Sum
from django.db.models.functions import Coalesce
from rest_framework import status
from rest_framework.exceptions import APIException, PermissionDenied

from apps.access.services import has_permission
from apps.accounting.models import AccountCategory, EventKind, EventStatus, PostingEvent
from apps.accounting.posting import business_today
from apps.accounting.reports import open_items, posted_lines
from apps.audit.services import record_event
from apps.customers.models import Customer

from .models import (
    OPEN_ORDER_STATUSES,
    CreditOverride,
    SalesCreditNote,
    SalesInvoice,
    SalesOrder,
)

ZERO = Decimal(0)


class CreditRefused(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_code = "credit_limit_exceeded"

    def __init__(self, message: str, code: str, exposure: Exposure, amount: Decimal) -> None:
        super().__init__(message, code)
        self.extra_details = {"credit": exposure.as_dict(), "order_amount": str(amount)}


class CreditOverrideDenied(PermissionDenied):
    default_detail = "You are not allowed to go over a customer's credit."

    def __init__(self, customer: Customer, branch: Any, audit: dict[str, Any]) -> None:
        super().__init__()
        self.customer, self.branch, self.audit = customer, branch, audit


def audit_refusal(exc: CreditOverrideDenied, *, user: Any, request: Any = None) -> None:
    """Record a refused override. Call outside the rolled-back transaction."""
    record_event(
        "credit.override_refused", actor=user, organization_id=exc.customer.organization_id,
        branch_id=getattr(exc.branch, "pk", None), entity=exc.customer, request=request,
        metadata=exc.audit,
    )  # fmt: skip


@dataclass(frozen=True)
class Exposure:
    credit_limit: Decimal
    receivable: Decimal  # posted ledger balance
    unposted_invoices: Decimal
    open_orders: Decimal  # confirmed, not yet invoiced
    exposure: Decimal
    available: Decimal
    overdue: Decimal
    on_hold: bool
    hold_reason: str
    payment_terms_days: int

    def as_dict(self) -> dict[str, Any]:
        return {k: (str(v) if isinstance(v, Decimal) else v) for k, v in asdict(self).items()}


def lock_customer(customer_id: Any) -> Customer:
    return Customer.objects.select_for_update().get(pk=customer_id)


def _unposted_till(customer: Customer) -> Decimal:
    """Till sales charged to the account (less returns credited to it) whose postings
    have not reached the ledger yet."""
    from apps.sales.models import PaymentMethod, Sale, SalePayment, SaleReturn

    on_account = PaymentMethod.ON_ACCOUNT
    sales = Sale.objects.filter(customer=customer, payments__method=on_account).values_list(
        "pk", flat=True
    )
    pending = set(
        PostingEvent.objects.filter(
            organization_id=customer.organization_id,
            kind=EventKind.POS_SALE,
            source_id__in=[str(pk) for pk in sales],
        )
        .exclude(status=EventStatus.POSTED)
        .values_list("source_id", flat=True)
    )
    charged = SalePayment.objects.filter(sale_id__in=pending, method=on_account).aggregate(
        v=Coalesce(Sum("amount"), ZERO)
    )["v"]
    returns = SaleReturn.objects.filter(
        sale__customer=customer, refund_method=on_account
    ).values_list("pk", "refund_total")
    pending_returns = set(
        PostingEvent.objects.filter(
            organization_id=customer.organization_id,
            kind=EventKind.SALE_RETURN,
            source_id__in=[str(pk) for pk, _ in returns],
        )
        .exclude(status=EventStatus.POSTED)
        .values_list("source_id", flat=True)
    )
    credited = sum((t for pk, t in returns if str(pk) in pending_returns), ZERO)
    return Decimal(charged) - credited


def exposure(customer: Customer, *, today: datetime.date | None = None) -> Exposure:
    org = customer.organization_id
    lines = posted_lines(org).filter(
        account__category=AccountCategory.RECEIVABLE, customer_id=customer.pk
    )
    receivable = lines.aggregate(b=Coalesce(Sum(F("debit") - F("credit")), ZERO))["b"]
    invoices = {
        str(pk): total
        for pk, total in SalesInvoice.objects.filter(customer=customer).values_list("pk", "total")
    }
    posted = set(
        PostingEvent.objects.filter(
            organization_id=org,
            kind=EventKind.SALES_INVOICE,
            status=EventStatus.POSTED,
            source_id__in=list(invoices),
        ).values_list("source_id", flat=True)
    )
    unposted = sum((t for pk, t in invoices.items() if pk not in posted), ZERO)
    unposted += _unposted_till(customer)
    credits = {
        str(pk): total
        for pk, total in SalesCreditNote.objects.filter(customer=customer).values_list(
            "pk", "total"
        )
    }
    credited = set(
        PostingEvent.objects.filter(
            organization_id=org, kind=EventKind.CREDIT_NOTE, status=EventStatus.POSTED,
            source_id__in=list(credits),
        ).values_list("source_id", flat=True)
    )  # fmt: skip
    unposted -= sum((t for pk, t in credits.items() if pk not in credited), ZERO)
    open_orders = SalesOrder.objects.filter(
        customer=customer, status__in=OPEN_ORDER_STATUSES
    ).aggregate(v=Coalesce(Sum(F("total") - F("invoiced_total")), ZERO))["v"]
    today = today or business_today()
    overdue = sum(
        (
            Decimal(i["balance"])
            for i in open_items(org, "receivable", party_id=customer.pk)
            if i["due_date"]
            and datetime.date.fromisoformat(i["due_date"]) < today
            and Decimal(i["balance"]) > 0
        ),
        ZERO,
    )
    total = receivable + unposted + open_orders
    return Exposure(
        credit_limit=customer.credit_limit,
        receivable=receivable,
        unposted_invoices=unposted,
        open_orders=open_orders,
        exposure=total,
        available=customer.credit_limit - total,
        overdue=overdue,
        on_hold=customer.credit_hold,
        hold_reason=customer.credit_hold_reason,
        payment_terms_days=customer.payment_terms_days,
    )


def check_credit(
    customer: Customer,
    amount: Decimal,
    *,
    branch: Any,
    user: Any,
    override_reason: str = "",
    request: Any = None,
    document: str = "",
) -> CreditOverride | None:
    """Raise unless ``amount`` more fits the customer's credit. The caller must hold
    the customer row lock (``lock_customer``) for the rest of its transaction.

    With ``override_reason`` and ``customers.credit_override`` for the branch, the
    order goes ahead and the override is recorded and audited."""
    current = exposure(customer)
    if not customer.credit_hold and current.exposure + amount <= customer.credit_limit:
        return None
    if customer.credit_hold:
        message = f"{customer.name} is on credit hold: {customer.credit_hold_reason}"
        code = "credit_hold"
    else:
        message = (
            f"This order ({amount}) is more than {customer.name}'s available credit "
            f"({current.available} of {customer.credit_limit})."
        )
        code = "credit_limit_exceeded"
    reason = override_reason.strip()
    if not reason:
        raise CreditRefused(message, code, current, amount)
    audit = {
        "customer": customer.code,
        "document": document,
        "order_amount": str(amount),
        "exposure": str(current.exposure),
        "credit_limit": str(customer.credit_limit),
        "on_hold": customer.credit_hold,
        "reason": reason,
    }
    if not has_permission(user, "customers.credit_override", branch=branch):
        # Audited by the caller after its transaction rolls back (see audit_refusal).
        raise CreditOverrideDenied(customer, branch, audit)
    override = CreditOverride.objects.create(
        organization_id=customer.organization_id,
        customer=customer,
        credit_limit=customer.credit_limit,
        exposure=current.exposure,
        order_amount=amount,
        on_hold=customer.credit_hold,
        reason=reason,
        approved_by=user,
    )
    record_event(
        "credit.overridden", actor=user, organization_id=customer.organization_id,
        branch_id=getattr(branch, "pk", None), entity=customer, request=request, metadata=audit,
    )  # fmt: skip
    return override
