"""Queue posting events for business records created before accounting existed.

Running it twice changes nothing: events are unique per source. Stock movements
are grouped per document, because older movements were not grouped into posting
batches when they were made.
"""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
from typing import Any

from django.db import transaction

from .models import EventKind, PostingEvent
from .outbox import enqueue


def backfill(organization_id: Any) -> dict[str, int]:
    from apps.delivery.models import Delivery, DeliveryStatus
    from apps.inventory.models import StockMovement
    from apps.payments.models import OnlinePayment, PaymentRefund, PaymentStatus, RefundStatus
    from apps.pos.models import CashMovement, RegisterSession, SessionStatus
    from apps.purchasing.models import InvoiceStatus, SupplierInvoice
    from apps.sales.models import Sale, SaleReturn, SaleStatus
    from apps.shop.models import FulfilmentMethod, FulfilmentStatus, OnlineOrder

    org = {"organization_id": organization_id}
    counts: dict[str, int] = defaultdict(int)

    def add(kind: str, source_id: Any, at: Any, number: str = "", **payload: Any) -> None:
        if enqueue(organization_id, kind, source_id, number=number, occurred_at=at,
                   payload=payload or None) is not None:  # fmt: skip
            counts[kind] += 1

    with transaction.atomic():
        covered: set[int] = set()
        for payload in PostingEvent.objects.filter(**org, kind=EventKind.STOCK).values_list(
            "payload", flat=True
        ):
            covered.update(payload.get("movement_ids", []))
        groups: dict[tuple[str, str], list[Any]] = defaultdict(list)
        for m in (
            StockMovement.objects.filter(**org)
            .exclude(value=0)
            .order_by("id")
            .only("id", "document_type", "document_id", "document_number", "posted_at")
        ):
            if m.pk not in covered:
                groups[(m.document_type, m.document_id or f"#{m.pk}")].append(m)
        for movements in groups.values():
            first = movements[0]
            add(EventKind.STOCK, f"backfill-{first.pk}", first.posted_at,
                first.document_number, movement_ids=[m.pk for m in movements])  # fmt: skip

        for sale in Sale.objects.filter(**org, status=SaleStatus.COMPLETED):
            add(EventKind.POS_SALE, sale.pk, sale.completed_at, sale.number)
        for ret in SaleReturn.objects.filter(**org):
            add(EventKind.SALE_RETURN, ret.pk, ret.created_at, ret.number)
        for move in CashMovement.objects.filter(session__organization_id=organization_id):
            add(EventKind.CASH_MOVEMENT, move.pk, move.created_at, move.session.number)
        for session in RegisterSession.objects.filter(**org, status=SessionStatus.CLOSED).exclude(
            difference=0
        ):
            add(EventKind.SESSION_CLOSE, session.pk, session.closed_at, session.number)
        for payment in OnlinePayment.objects.filter(**org, status=PaymentStatus.SUCCEEDED):
            add(EventKind.ONLINE_PAYMENT, payment.pk, payment.succeeded_at,
                payment.provider_reference)  # fmt: skip
        for refund in PaymentRefund.objects.filter(**org, status=RefundStatus.SUCCEEDED):
            add(EventKind.ONLINE_REFUND, refund.pk, refund.completed_at)

        delivered: dict[str, Decimal] = defaultdict(Decimal)
        fee_taken: set[Any] = set()
        for delivery in (
            Delivery.objects.filter(order__organization_id=organization_id,
                                    status=DeliveryStatus.DELIVERED)
            .select_related("order")
            .prefetch_related("lines")
            .order_by("delivered_at")
        ):  # fmt: skip
            lines = []
            for line in delivery.lines.all():
                if not line.delivered_quantity:
                    continue
                key = str(line.order_line_id)
                before = delivered[key]
                delivered[key] = before + line.delivered_quantity
                lines.append({"order_line": key, "before": str(before),
                              "after": str(delivered[key])})  # fmt: skip
            first = delivery.order_id not in fee_taken
            fee_taken.add(delivery.order_id)
            add(EventKind.DELIVERY, delivery.pk, delivery.delivered_at, delivery.number,
                lines=lines, fee=str(delivery.order.delivery_fee if first else 0))  # fmt: skip
        for order in OnlineOrder.objects.filter(
            **org, fulfilment_method=FulfilmentMethod.PICKUP,
            fulfilment_status=FulfilmentStatus.FULFILLED,
        ):  # fmt: skip
            add(EventKind.PICKUP, order.pk, order.fulfilled_at, order.number)
        for invoice in SupplierInvoice.objects.filter(
            **org, status__in=[InvoiceStatus.MATCHED, InvoiceStatus.ACCEPTED]
        ):
            add(EventKind.SUPPLIER_INVOICE, invoice.pk, invoice.created_at, invoice.number)
    return dict(counts)
