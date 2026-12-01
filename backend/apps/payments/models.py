"""Online payments through a provider (hosted checkout), the provider's webhook
events and refunds. No card numbers or CVV ever reach this system. See ADR-0009."""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models import F, Q

from apps.core.decimals import AmountField
from apps.core.models import UUIDModel
from apps.organizations.models import Organization
from apps.shop.models import OnlineOrder


class PaymentStatus(models.TextChoices):
    PENDING = "pending", "Waiting for the customer"
    SUCCEEDED = "succeeded", "Paid"
    FAILED = "failed", "Failed"
    CANCELLED = "cancelled", "Cancelled"


class OnlinePayment(UUIDModel):
    """One attempt to pay for an order at the provider. A failed attempt can be
    followed by another one while the order is still waiting for payment."""

    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    order = models.ForeignKey(OnlineOrder, on_delete=models.PROTECT, related_name="payments")
    provider = models.CharField(max_length=20)
    provider_reference = models.CharField(max_length=100)
    amount = AmountField()
    currency = models.CharField(max_length=3)
    status = models.CharField(
        max_length=10, choices=PaymentStatus.choices, default=PaymentStatus.PENDING
    )
    checkout_url = models.URLField(max_length=500)
    return_url = models.URLField(max_length=500)
    failure_reason = models.CharField(max_length=200, blank=True)
    succeeded_at = models.DateTimeField(null=True, blank=True)
    # True for the one payment that paid the order. A payment that arrives after the
    # order was paid, cancelled or expired is refunded instead.
    applied_to_order = models.BooleanField(default=False)
    refunded_amount = AmountField(default=0)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                "provider", "provider_reference", name="uniq_payment_provider_reference"
            ),
            models.CheckConstraint(condition=Q(amount__gt=0), name="payment_amount_positive"),
            models.CheckConstraint(
                condition=Q(refunded_amount__gte=0, refunded_amount__lte=F("amount")),
                name="payment_refund_lte_amount",
            ),
            # At most one payment pays an order.
            models.UniqueConstraint(
                "order", condition=Q(applied_to_order=True), name="uniq_applied_payment_per_order"
            ),
            models.CheckConstraint(
                condition=Q(applied_to_order=False) | Q(status="succeeded"),
                name="applied_payment_succeeded",
            ),
        ]


class PaymentEvent(models.Model):
    """Every webhook event, stored once. A repeated delivery of the same event id is
    recognised by the unique constraint and changes nothing."""

    id = models.BigAutoField(primary_key=True)
    provider = models.CharField(max_length=20)
    event_id = models.CharField(max_length=100)
    event_type = models.CharField(max_length=40)
    payment = models.ForeignKey(
        OnlinePayment, on_delete=models.PROTECT, null=True, blank=True, related_name="events"
    )
    payload = models.JSONField(default=dict)
    result = models.CharField(max_length=40, blank=True)
    received_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]
        constraints = [
            models.UniqueConstraint("provider", "event_id", name="uniq_payment_event"),
        ]

    def __str__(self) -> str:
        return f"{self.provider}:{self.event_id}"


class RefundStatus(models.TextChoices):
    PENDING = "pending", "In progress"
    SUCCEEDED = "succeeded", "Refunded"
    FAILED = "failed", "Failed"


class PaymentRefund(UUIDModel):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    payment = models.ForeignKey(OnlinePayment, on_delete=models.PROTECT, related_name="refunds")
    order = models.ForeignKey(OnlineOrder, on_delete=models.PROTECT, related_name="refunds")
    amount = AmountField()
    status = models.CharField(
        max_length=10, choices=RefundStatus.choices, default=RefundStatus.PENDING
    )
    provider_reference = models.CharField(max_length=100, blank=True)
    reason = models.CharField(max_length=200)
    idempotency_key = models.CharField(max_length=64)
    request_hash = models.CharField(max_length=64)
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    failure_reason = models.CharField(max_length=200, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                "organization", "idempotency_key", name="uniq_payment_refund_idempotency"
            ),
            models.CheckConstraint(condition=Q(amount__gt=0), name="refund_amount_positive"),
        ]
