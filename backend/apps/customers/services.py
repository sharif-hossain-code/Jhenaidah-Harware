"""Customer credit settings, payment reminders and purchase history (Phase 8)."""

from __future__ import annotations

import datetime
from decimal import Decimal
from typing import Any

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.audit.services import record_event

from .models import Communication, CommunicationKind, CreditChange, Customer

ZERO = Decimal(0)
REMINDER_EVERY_DAYS = 7


def set_credit(
    customer: Customer,
    *,
    user: Any,
    reason: str,
    credit_limit: Decimal | None = None,
    payment_terms_days: int | None = None,
    credit_hold: bool | None = None,
    hold_reason: str = "",
    request: Any = None,
) -> Customer:
    """Change credit limit, terms or hold. Every change is kept with its reason."""
    if not reason.strip():
        raise ValidationError({"reason": "Give a reason for the change."})
    with transaction.atomic():
        locked = Customer.objects.select_for_update().get(pk=customer.pk)
        before = (locked.credit_limit, locked.payment_terms_days, locked.credit_hold)
        if credit_limit is not None:
            if credit_limit < 0:
                raise ValidationError({"credit_limit": "A credit limit cannot be negative."})
            locked.credit_limit = credit_limit
        if payment_terms_days is not None:
            if not 0 <= payment_terms_days <= 365:
                raise ValidationError({"payment_terms_days": "Between 0 and 365 days."})
            locked.payment_terms_days = payment_terms_days
        if credit_hold is not None:
            locked.credit_hold = credit_hold
            locked.credit_hold_reason = (
                (hold_reason.strip() or reason.strip())[:300] if credit_hold else ""
            )
        after = (locked.credit_limit, locked.payment_terms_days, locked.credit_hold)
        if before == after:
            return locked
        locked.save()
        CreditChange.objects.create(
            customer=locked,
            credit_limit_before=before[0], credit_limit_after=after[0],
            terms_before=before[1], terms_after=after[1],
            hold_before=before[2], hold_after=after[2],
            reason=reason.strip()[:300], changed_by=user,
        )  # fmt: skip
        record_event(
            "customer.credit_changed", actor=user, entity=locked, request=request,
            organization_id=locked.organization_id,
            metadata={
                "code": locked.code, "reason": reason.strip(),
                "credit_limit": [str(before[0]), str(after[0])],
                "payment_terms_days": [before[1], after[1]],
                "credit_hold": [before[2], after[2]],
            },
        )  # fmt: skip
    return locked


# --- Reminders ---------------------------------------------------------------------


def overdue_items(customer: Customer, today: datetime.date) -> list[dict[str, Any]]:
    from apps.accounting.reports import open_items

    return [
        item
        for item in open_items(customer.organization_id, "receivable", party_id=customer.pk)
        if item["due_date"]
        and datetime.date.fromisoformat(item["due_date"]) < today
        and Decimal(item["balance"]) > 0
    ]


def _reminder_text(customer: Customer, items: list[dict[str, Any]], today: datetime.date) -> str:
    total = sum((Decimal(i["balance"]) for i in items), ZERO)
    rows = "\n".join(
        f"  {i['reference']}  due {i['due_date']}  {Decimal(i['balance']):,.2f}" for i in items
    )
    return (
        f"Dear {customer.name},\n\n"
        f"Our records show these invoices are past their due date as of {today}:\n\n"
        f"{rows}\n\nTotal overdue: {total:,.2f} QAR\n\n"
        "If you have already paid, thank you, and please ignore this message. "
        "For a full statement or any question, reply to this email.\n"
    )


def send_reminder(
    customer: Customer,
    *,
    user: Any = None,
    today: datetime.date | None = None,
    request: Any = None,
) -> Communication | None:
    """Email the customer their overdue invoices and log it. None when nothing is
    overdue. Without an email address the reminder is logged for a phone call."""
    today = today or _business_today()
    items = overdue_items(customer, today)
    if not items:
        return None
    body = _reminder_text(customer, items, today)
    total = sum((Decimal(i["balance"]) for i in items), ZERO)
    subject = f"Payment reminder: {total:,.2f} QAR overdue"
    if customer.email:
        send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [customer.email])
    else:
        subject += " (no email address: call the customer)"
    entry = Communication.objects.create(
        customer=customer,
        kind=CommunicationKind.REMINDER,
        subject=subject,
        body=body,
        occurred_at=timezone.now(),
        automatic=user is None,
        recorded_by=user if getattr(user, "is_authenticated", False) else None,
    )
    record_event(
        "customer.reminder_sent", actor=user, entity=customer, request=request,
        organization_id=customer.organization_id,
        metadata={"code": customer.code, "overdue": str(total), "emailed": bool(customer.email)},
    )  # fmt: skip
    return entry


def send_overdue_reminders(
    organization_id: Any = None, *, today: datetime.date | None = None
) -> int:
    """Remind each customer with overdue invoices, at most once a week."""
    from apps.accounting.models import AccountCategory, JournalLine, JournalStatus

    today = today or _business_today()
    since = timezone.now() - datetime.timedelta(days=REMINDER_EVERY_DAYS)
    lines = JournalLine.objects.filter(
        entry__status=JournalStatus.POSTED,
        account__category=AccountCategory.RECEIVABLE,
        customer__isnull=False,
        due_date__lt=today,
    )
    customers = Customer.objects.filter(is_active=True)
    if organization_id is not None:
        lines = lines.filter(entry__organization_id=organization_id)
        customers = customers.filter(organization_id=organization_id)
    owing = set(lines.values_list("customer_id", flat=True).distinct())
    sent = 0
    for customer in customers.filter(pk__in=owing):
        recent = Communication.objects.filter(
            customer=customer, kind=CommunicationKind.REMINDER, occurred_at__gte=since
        ).exists()
        if not recent and send_reminder(customer, today=today) is not None:
            sent += 1
    return sent


# --- Purchase history --------------------------------------------------------------


def purchase_history(
    customer: Customer, *, branch_ids: Any, limit: int = 200
) -> list[dict[str, Any]]:
    """Till sales, online orders, quotations, sales orders and invoices, newest first.
    Only documents of branches in ``branch_ids`` (where the user may see sales)."""
    from apps.orders.models import Quotation, SalesInvoice, SalesOrder
    from apps.sales.models import Sale, SaleStatus
    from apps.shop.models import OnlineOrder

    rows: list[dict[str, Any]] = []

    def add(kind: str, doc: Any, when: Any, total: Decimal, status: str, label: str) -> None:
        rows.append({
            "kind": kind, "id": str(doc.pk), "number": doc.number,
            "date": (when.date() if isinstance(when, datetime.datetime) else when).isoformat(),
            "branch": doc.branch.code, "total": str(total), "status": status,
            "status_label": label,
        })  # fmt: skip

    for sale in Sale.objects.filter(
        customer=customer, status=SaleStatus.COMPLETED, branch_id__in=branch_ids
    ).select_related("branch")[:limit]:
        add("pos_sale", sale, timezone.localtime(sale.completed_at), sale.total, sale.status,
            sale.get_status_display())  # fmt: skip
    for order in OnlineOrder.objects.filter(
        customer=customer, branch_id__in=branch_ids
    ).select_related("branch")[:limit]:
        add("online_order", order, timezone.localtime(order.created_at), order.total,
            order.status, order.get_status_display())  # fmt: skip
    for q in Quotation.objects.filter(customer=customer, branch_id__in=branch_ids).select_related(
        "branch"
    )[:limit]:
        add("quotation", q, timezone.localtime(q.created_at), q.total, q.status,
            q.get_status_display())  # fmt: skip
    for o in SalesOrder.objects.filter(customer=customer, branch_id__in=branch_ids).select_related(
        "branch"
    )[:limit]:
        add("sales_order", o, timezone.localtime(o.created_at), o.total, o.status,
            o.get_status_display())  # fmt: skip
    for inv in SalesInvoice.objects.filter(
        customer=customer, branch_id__in=branch_ids
    ).select_related("branch")[:limit]:
        add("sales_invoice", inv, inv.date, inv.total, "issued", f"Due {inv.due_date}")
    rows.sort(key=lambda r: (r["date"], r["number"]), reverse=True)
    return rows[:limit]


def _business_today() -> datetime.date:
    from apps.accounting.posting import business_today

    return business_today()
