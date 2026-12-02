"""Online payment workflows (ADR-0009).

- ``start_payment`` opens a hosted checkout at the provider for an unpaid order.
- ``handle_webhook`` verifies a provider event, stores it once (a repeated delivery
  changes nothing) and applies it: a successful payment confirms the order, a
  refund event completes the refund.
- ``request_refund`` refunds a payment. Refunding the payment that paid an order
  before it is handed over also cancels the order and releases its stock. Each
  refund request carries an idempotency key.
"""

from __future__ import annotations

import logging
from decimal import Decimal
from functools import partial
from typing import Any

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounting.models import EventKind
from apps.accounting.outbox import enqueue
from apps.audit.services import record_event
from apps.sales.services import request_hash
from apps.shop import services as shop
from apps.shop.models import NotificationKind, OnlineOrder, OrderPaymentStatus
from apps.shop.notifications import queue as queue_notification

from .models import OnlinePayment, PaymentEvent, PaymentRefund, PaymentStatus, RefundStatus
from .providers import ProviderError, WebhookEvent, get_provider

logger = logging.getLogger(__name__)


# --- Paying --------------------------------------------------------------------------


def start_payment(order: OnlineOrder, *, return_url: str) -> OnlinePayment:
    """Open a checkout at the provider, or reuse the one still waiting for the customer."""
    order = shop.expire_if_due(order)
    if not order.is_open_for_payment:
        raise shop.ShopConflict("This order is no longer waiting for payment.", "not_payable")
    pending = (
        OnlinePayment.objects.filter(order=order, status=PaymentStatus.PENDING)
        .order_by("-created_at")
        .first()
    )
    if pending is not None and pending.return_url == return_url:
        return pending
    provider = get_provider()
    payment = OnlinePayment(
        organization_id=order.organization_id,
        order=order,
        provider=provider.code,
        amount=order.total,
        currency=order.currency,
        return_url=return_url,
    )
    session = provider.create_checkout(payment)
    payment.provider_reference = session.reference
    payment.checkout_url = session.redirect_url
    with transaction.atomic():
        OnlinePayment.objects.filter(order=order, status=PaymentStatus.PENDING).update(
            status=PaymentStatus.CANCELLED, updated_at=timezone.now()
        )
        payment.save()
    return payment


# --- Webhooks ------------------------------------------------------------------------


def handle_webhook(provider_code: str, headers: dict[str, str], body: bytes) -> str:
    """Verify, store once and apply a provider event. Returns what happened."""
    provider = get_provider(provider_code)
    event = provider.parse_webhook({k.lower(): v for k, v in headers.items()}, body)
    late_payments: list[str] = []
    with transaction.atomic():
        try:
            with transaction.atomic():
                stored = PaymentEvent.objects.create(
                    provider=provider.code,
                    event_id=event.event_id,
                    event_type=event.type,
                    payload=event.raw,
                )
        except IntegrityError:
            return "duplicate"
        result, payment = _apply(provider.code, event, late_payments)
        stored.result = result
        stored.payment = payment
        stored.save(update_fields=["result", "payment"])
    for payment_id in late_payments:
        transaction.on_commit(partial(_refund_unapplied, payment_id))
    return result


def _apply(
    provider_code: str, event: WebhookEvent, late_payments: list[str]
) -> tuple[str, OnlinePayment | None]:
    if event.type in ("payment.succeeded", "payment.failed"):
        payment = (
            OnlinePayment.objects.select_for_update()
            .filter(provider=provider_code, provider_reference=event.payment_reference)
            .first()
        )
        if payment is None:
            logger.warning("webhook for unknown payment %s", event.payment_reference)
            return "unknown_payment", None
        if event.type == "payment.failed":
            if payment.status in (PaymentStatus.PENDING, PaymentStatus.CANCELLED):
                payment.status = PaymentStatus.FAILED
                payment.failure_reason = event.reason or "Declined"
                payment.save(update_fields=["status", "failure_reason", "updated_at"])
                return "payment_failed", payment
            return "ignored", payment
        if payment.status == PaymentStatus.SUCCEEDED:
            return "already_recorded", payment
        if event.amount != payment.amount or event.currency != payment.currency:
            logger.warning("payment %s amount does not match", payment.pk)
        payment.status = PaymentStatus.SUCCEEDED
        payment.succeeded_at = timezone.now()
        amount = event.amount if event.amount is not None else Decimal(0)
        applied = (
            amount == payment.amount
            and event.currency == payment.currency
            and shop.apply_payment(payment.order_id, amount, event.currency)
        )
        payment.applied_to_order = applied
        if amount != payment.amount and amount > 0:
            payment.amount = amount  # what was actually captured, so it can be refunded
        payment.save(
            update_fields=["status", "succeeded_at", "applied_to_order", "amount", "updated_at"]
        )
        if payment.amount > 0:
            enqueue(
                payment.organization_id,
                EventKind.ONLINE_PAYMENT,
                payment.pk,
                number=payment.provider_reference,
            )
        if not applied:
            late_payments.append(str(payment.pk))
            return "payment_not_applied", payment
        return "order_paid", payment
    if event.type in ("refund.succeeded", "refund.failed"):
        refund = (
            PaymentRefund.objects.filter(pk=shop._uuid_or_none(event.refund_id)).first()
            if event.refund_id
            else PaymentRefund.objects.filter(provider_reference=event.refund_reference).first()
        )
        if refund is None:
            return "unknown_refund", None
        if event.type == "refund.succeeded":
            return complete_refund(refund, reference=event.refund_reference), refund.payment
        return fail_refund(refund, reason=event.reason or "Refused by the provider"), refund.payment
    return "ignored", None


def _refund_unapplied(payment_id: str) -> None:
    """A payment that could not pay its order (paid twice, or after the order was
    cancelled) is given back automatically."""
    payment = OnlinePayment.objects.select_related("order").get(pk=payment_id)
    try:
        request_refund(
            order=payment.order,
            payment=payment,
            user=None,
            reason="Paid after the order was paid, cancelled or expired",
            idempotency_key=f"auto-{payment.pk.hex}",
        )
    except Exception:  # noqa: BLE001 - staff see the payment without a refund
        logger.exception("automatic refund of payment %s failed", payment_id)


# --- Refunds -------------------------------------------------------------------------


def request_refund(
    *,
    order: OnlineOrder,
    user: Any,
    reason: str,
    idempotency_key: str,
    payment: OnlinePayment | None = None,
    request: Any = None,
    returned_amount: Decimal | None = None,
) -> PaymentRefund:
    """Refund what is left of a payment (by default, the one that paid the order).

    ``returned_amount`` refunds that much for goods taken back by a return request
    (``apps.returns``): the order stays fulfilled and only that amount goes back."""
    key = shop._check_key(idempotency_key)
    digest = request_hash(
        {"order": str(order.pk), "payment": str(payment.pk) if payment else None, "reason": reason,
         "amount": str(returned_amount) if returned_amount is not None else None}
    )  # fmt: skip
    existing = PaymentRefund.objects.filter(
        organization_id=order.organization_id, idempotency_key=key
    ).first()
    if existing is not None:
        if existing.request_hash != digest:
            raise shop.ShopConflict(
                "This idempotency key was already used for a different refund.",
                "idempotency_key_reused",
            )
        return existing
    with transaction.atomic():
        locked_order = shop.lock_order(order.pk)
        if payment is None:
            payment = (
                OnlinePayment.objects.select_for_update()
                .filter(order=locked_order, applied_to_order=True)
                .first()
            )
        else:
            payment = OnlinePayment.objects.select_for_update().get(pk=payment.pk)
        if payment is None or payment.status != PaymentStatus.SUCCEEDED:
            raise shop.ShopConflict("This order has no payment to refund.", "not_paid")
        in_progress = PaymentRefund.objects.filter(
            payment=payment, status__in=[RefundStatus.PENDING, RefundStatus.SUCCEEDED]
        )
        amount = (
            payment.amount
            - payment.refunded_amount
            - sum((r.amount for r in in_progress if r.status == RefundStatus.PENDING), Decimal(0))
        )
        if amount <= 0:
            raise shop.ShopConflict("This payment was already refunded.", "already_refunded")
        if returned_amount is not None:
            # Never more than is left of the payment.
            if returned_amount <= 0 or returned_amount > amount:
                raise shop.ShopConflict(
                    "That is more than is left to refund on this order.", "over_refund"
                )
            amount = returned_amount
        elif payment.applied_to_order:
            if locked_order.fulfilment_status in (
                shop.FulfilmentStatus.FULFILLED,
                shop.FulfilmentStatus.PARTIALLY_FULFILLED,
            ):
                raise shop.ShopConflict(
                    "The goods were already handed over. Take them back as a return first.",
                    "already_fulfilled",
                )
            shop.require_nothing_on_the_road(locked_order)
            if locked_order.payment_status not in (
                OrderPaymentStatus.PAID,
                OrderPaymentStatus.REFUND_PENDING,
            ):
                raise shop.ShopConflict("This order was already refunded.", "already_refunded")
            if locked_order.status == shop.OrderStatus.CONFIRMED:
                shop.cancel_for_refund(locked_order, user=user, reason=reason)
            else:
                locked_order.payment_status = OrderPaymentStatus.REFUND_PENDING
                locked_order.save(update_fields=["payment_status", "updated_at"])
        refund = PaymentRefund.objects.create(
            organization_id=order.organization_id,
            payment=payment,
            order=locked_order,
            amount=amount,
            reason=reason[:200],
            idempotency_key=key,
            request_hash=digest,
            requested_by=user if getattr(user, "is_authenticated", False) else None,
        )
        record_event(
            "online_order.refund_requested",
            actor=user,
            actor_label="" if user else "automatic",
            organization_id=order.organization_id,
            branch_id=locked_order.branch_id,
            entity=locked_order,
            request=request,
            metadata={
                "number": locked_order.number,
                "refund": str(refund.pk),
                "amount": str(amount),
                "reason": reason,
            },
        )
    # Outside the transaction: the provider may call our webhook before it answers.
    provider = get_provider(payment.provider)
    try:
        result = provider.refund(refund)
    except ProviderError as exc:
        fail_refund(refund, reason=str(exc.detail))
        refund.refresh_from_db()
        return refund
    refund.refresh_from_db()
    if result.status == "succeeded":
        complete_refund(refund, reference=result.reference)
    elif result.status == "failed":
        fail_refund(refund, reason="Refused by the provider")
    elif not refund.provider_reference:
        PaymentRefund.objects.filter(pk=refund.pk, provider_reference="").update(
            provider_reference=result.reference
        )
    refund.refresh_from_db()
    return refund


def complete_refund(refund: PaymentRefund, *, reference: str = "") -> str:
    with transaction.atomic():
        refund = PaymentRefund.objects.select_for_update().get(pk=refund.pk)
        if refund.status != RefundStatus.PENDING:
            return "already_recorded"
        refund.status = RefundStatus.SUCCEEDED
        refund.completed_at = timezone.now()
        if reference:
            refund.provider_reference = reference
        refund.save(update_fields=["status", "completed_at", "provider_reference", "updated_at"])
        enqueue(refund.organization_id, EventKind.ONLINE_REFUND, refund.pk)
        payment = OnlinePayment.objects.select_for_update().get(pk=refund.payment_id)
        payment.refunded_amount += refund.amount
        payment.save(update_fields=["refunded_amount", "updated_at"])
        if payment.applied_to_order:
            order = shop.lock_order(refund.order_id)
            order.refunded_total += refund.amount
            if order.refunded_total >= order.paid_total:
                order.payment_status = OrderPaymentStatus.REFUNDED
            order.save(update_fields=["refunded_total", "payment_status", "updated_at"])
            queue_notification(order, NotificationKind.REFUNDED)
        record_event(
            "online_order.refunded",
            actor_label="payment provider",
            organization_id=refund.organization_id,
            entity=refund.order,
            metadata={"refund": str(refund.pk), "amount": str(refund.amount)},
        )
    return "refund_succeeded"


def fail_refund(refund: PaymentRefund, *, reason: str) -> str:
    with transaction.atomic():
        refund = PaymentRefund.objects.select_for_update().get(pk=refund.pk)
        if refund.status != RefundStatus.PENDING:
            return "already_recorded"
        refund.status = RefundStatus.FAILED
        refund.failure_reason = reason[:200]
        refund.save(update_fields=["status", "failure_reason", "updated_at"])
        if refund.payment.applied_to_order:
            order = shop.lock_order(refund.order_id)
            if order.payment_status == OrderPaymentStatus.REFUND_PENDING:
                # Still paid: the refund can be tried again.
                order.payment_status = OrderPaymentStatus.PAID
                order.save(update_fields=["payment_status", "updated_at"])
        record_event(
            "online_order.refund_failed",
            actor_label="payment provider",
            organization_id=refund.organization_id,
            entity=refund.order,
            metadata={"refund": str(refund.pk), "reason": reason},
        )
    return "refund_failed"
