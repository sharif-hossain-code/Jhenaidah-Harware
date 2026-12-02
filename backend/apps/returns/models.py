"""Return authorisations for online orders (Phase 9).

Till returns (``sales.SaleReturn``) and credit notes on trade invoices
(``orders.SalesCreditNote``) already take goods back with a manager's approval. Online
orders are different: the customer asks first, the goods come back later, and the
money goes back through the payment provider. A ``ReturnRequest`` (RMA) records each
step: requested, authorised or rejected, received into quarantine, inspected line by
line, and refunded. See ADR-0013.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.core.decimals import AmountField, QuantityField
from apps.core.models import UUIDModel
from apps.organizations.models import Branch, Organization, Warehouse
from apps.sales.models import Disposition
from apps.shop.models import OnlineOrder, OnlineOrderLine


class ReturnPolicy(UUIDModel):
    """How long after delivery a customer may ask to return goods. One per organization."""

    organization = models.OneToOneField(
        Organization, on_delete=models.PROTECT, related_name="return_policy"
    )
    window_days = models.PositiveIntegerField(default=14)
    # Unwanted but sound goods ("changed my mind"); faulty or wrong goods are always eligible.
    allow_change_of_mind = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(window_days__lte=365), name="return_window_lte_365")
        ]


class ReturnStatus(models.TextChoices):
    REQUESTED = "requested", "Waiting for authorisation"
    AUTHORISED = "authorised", "Authorised, waiting for the goods"
    REJECTED = "rejected", "Rejected"
    RECEIVED = "received", "Goods received"
    REFUNDED = "refunded", "Refunded"
    CANCELLED = "cancelled", "Cancelled"


# Return requests that still hold quantity against the order.
OPEN_STATUSES = (
    ReturnStatus.REQUESTED,
    ReturnStatus.AUTHORISED,
    ReturnStatus.RECEIVED,
    ReturnStatus.REFUNDED,
)


class ReturnReason(models.TextChoices):
    DEFECTIVE = "defective", "Faulty"
    DAMAGED_IN_TRANSIT = "damaged_in_transit", "Damaged on delivery"
    WRONG_ITEM = "wrong_item", "Wrong item sent"
    NOT_AS_DESCRIBED = "not_as_described", "Not as described"
    CHANGE_OF_MIND = "change_of_mind", "No longer needed"
    OTHER = "other", "Other"


class ReturnRequest(UUIDModel):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    number = models.CharField(max_length=40)
    order = models.ForeignKey(OnlineOrder, on_delete=models.PROTECT, related_name="returns")
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="+")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="+")
    status = models.CharField(max_length=12, choices=ReturnStatus.choices)
    reason = models.CharField(max_length=20, choices=ReturnReason.choices)
    note = models.CharField(max_length=300, blank=True)
    total = AmountField()  # refundable value of the goods asked back
    # The policy as it was when the customer asked (eligibility is judged on this).
    policy_snapshot = models.JSONField(default=dict)
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.CharField(max_length=300, blank=True)
    received_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    received_at = models.DateTimeField(null=True, blank=True)
    refund = models.OneToOneField(
        "payments.PaymentRefund",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="return_request",
    )
    refunded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    refunded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint("organization", "number", name="uniq_return_request_number"),
            models.CheckConstraint(condition=Q(total__gt=0), name="return_request_total_gt_0"),
            models.CheckConstraint(
                condition=~Q(status="rejected") | ~Q(decision_note=""),
                name="return_rejected_has_reason",
            ),
            models.CheckConstraint(
                condition=~Q(status__in=["received", "refunded"]) | Q(received_at__isnull=False),
                name="return_received_has_time",
            ),
        ]

    def __str__(self) -> str:
        return self.number


class ReturnRequestLine(UUIDModel):
    request = models.ForeignKey(ReturnRequest, on_delete=models.CASCADE, related_name="lines")
    order_line = models.ForeignKey(
        OnlineOrderLine, on_delete=models.PROTECT, related_name="return_lines"
    )
    quantity = QuantityField()  # in the order line's unit
    base_quantity = QuantityField()
    amount = AmountField()
    # Where the goods went back to (quarantine bucket) once received.
    allocations = models.JSONField(default=list, blank=True)
    disposition = models.CharField(max_length=10, choices=Disposition.choices, blank=True)
    disposition_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    disposition_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["order_line__line_no"]
        constraints = [
            models.UniqueConstraint("request", "order_line", name="uniq_return_request_line"),
            models.CheckConstraint(condition=Q(quantity__gt=0), name="return_req_line_qty_gt_0"),
            models.CheckConstraint(condition=Q(amount__gte=0), name="return_req_line_amount_gte_0"),
        ]
