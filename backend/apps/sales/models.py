"""Sales, their payments, and customer returns with refunds.

A sale is created complete in one checkout transaction (or kept as *suspended*
with no stock, payment or number). Completed sales are never edited: mistakes are
corrected with a return. Lines keep the pricing engine's snapshot and the stock
they were issued from, so later price, unit or cost changes never alter them.
See ADR-0008.
"""

from django.conf import settings
from django.db import models
from django.db.models import F, Q

from apps.catalog.models import ProductVariant, UnitOfMeasure
from apps.core.decimals import AmountField, FactorField, PriceField, QuantityField
from apps.core.models import UUIDModel
from apps.customers.models import Customer
from apps.organizations.models import Branch, Organization, Warehouse
from apps.pos.models import RegisterSession


class SaleStatus(models.TextChoices):
    SUSPENDED = "suspended", "Suspended"
    COMPLETED = "completed", "Completed"
    VOIDED = "voided", "Voided"


class Channel(models.TextChoices):
    POS = "pos", "Point of sale"


class Sale(UUIDModel):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="+")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="+")
    session = models.ForeignKey(
        RegisterSession, on_delete=models.PROTECT, null=True, blank=True, related_name="sales"
    )
    channel = models.CharField(max_length=10, choices=Channel.choices, default=Channel.POS)
    # Invoice / receipt number, given when the sale completes (``INV-<branch>-000001``).
    number = models.CharField(max_length=40, blank=True)
    status = models.CharField(max_length=10, choices=SaleStatus.choices)
    # No customer = walk-in (retail prices). Name and phone are kept as printed.
    customer = models.ForeignKey(
        Customer, on_delete=models.PROTECT, null=True, blank=True, related_name="sales"
    )
    customer_name = models.CharField(max_length=200, blank=True)
    customer_phone = models.CharField(max_length=30, blank=True)
    price_type = models.CharField(max_length=10)
    currency = models.CharField(max_length=3)
    subtotal = AmountField(default=0)  # at resolved prices
    discount_total = AmountField(default=0)
    total = AmountField(default=0)
    paid_total = AmountField(default=0)
    change_given = AmountField(default=0)
    refunded_total = AmountField(default=0)
    # Checkout requests carry a client key; a repeat returns the same sale.
    idempotency_key = models.CharField(max_length=64, blank=True)
    request_hash = models.CharField(max_length=64, blank=True)
    note = models.CharField(max_length=300, blank=True)
    # When an on-account part of the sale is due (sale date + the customer's terms).
    due_date = models.DateField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="+"
    )
    completed_at = models.DateTimeField(null=True, blank=True)
    completed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    discount_approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    voided_at = models.DateTimeField(null=True, blank=True)
    voided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    void_reason = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                "organization", "number", condition=~Q(number=""), name="uniq_sale_number"
            ),
            models.UniqueConstraint(
                "organization",
                "idempotency_key",
                condition=~Q(idempotency_key=""),
                name="uniq_sale_idempotency",
            ),
            models.CheckConstraint(
                condition=~Q(status="completed") | ~Q(number=""), name="completed_sale_has_number"
            ),
            models.CheckConstraint(
                condition=Q(
                    total__gte=0,
                    subtotal__gte=0,
                    paid_total__gte=0,
                    change_given__gte=0,
                    refunded_total__gte=0,
                ),
                name="sale_amounts_gte_0",
            ),
            models.CheckConstraint(
                condition=~Q(status="completed") | Q(paid_total=F("total")),
                name="completed_sale_is_paid",
            ),
            models.CheckConstraint(
                condition=Q(refunded_total__lte=F("total")), name="sale_refund_lte_total"
            ),
        ]

    def __str__(self) -> str:
        return self.number or f"Suspended sale {str(self.pk)[:8]}"


class SaleLine(UUIDModel):
    sale = models.ForeignKey(Sale, on_delete=models.CASCADE, related_name="lines")
    line_no = models.PositiveIntegerField()
    variant = models.ForeignKey(ProductVariant, on_delete=models.PROTECT, related_name="+")
    unit = models.ForeignKey(UnitOfMeasure, on_delete=models.PROTECT, related_name="+")
    quantity = QuantityField()  # in ``unit``
    factor = FactorField()  # base units per ``unit``
    base_quantity = QuantityField()
    resolved_unit_price = PriceField()
    unit_price = PriceField()  # charged
    discount_amount = AmountField(default=0)
    line_total = AmountField()
    price_snapshot = models.JSONField(default=dict)
    serials = models.JSONField(default=list, blank=True)
    # Where the stock came from: [{"location", "location_code", "lot", "lot_number",
    # "quantity" (base units), "value"}]. Returns go back to the same places.
    allocations = models.JSONField(default=list, blank=True)
    cost_value = PriceField(default=0)
    returned_quantity = QuantityField(default=0)  # in ``unit``
    refunded_amount = AmountField(default=0)

    class Meta:
        ordering = ["line_no"]
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name="sale_line_qty_gt_0"),
            models.CheckConstraint(condition=Q(unit_price__gte=0), name="sale_line_price_gte_0"),
            models.CheckConstraint(
                condition=Q(returned_quantity__gte=0) & Q(returned_quantity__lte=F("quantity")),
                name="sale_line_returned_lte_sold",
            ),
            models.CheckConstraint(
                condition=Q(refunded_amount__gte=0) & Q(refunded_amount__lte=F("line_total")),
                name="sale_line_refund_lte_total",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.sale} #{self.line_no}"


class PaymentMethod(models.TextChoices):
    CASH = "cash", "Cash"
    CARD = "card", "Card"
    BANK_TRANSFER = "bank_transfer", "Bank transfer"
    # The customer's credit account (Phase 8): a receivable instead of money.
    ON_ACCOUNT = "on_account", "On account"


class SalePayment(UUIDModel):
    """Part of a sale's total paid by one method. ``amount`` is what is applied to the
    sale; for cash, ``tendered - amount`` was given back as change."""

    sale = models.ForeignKey(Sale, on_delete=models.CASCADE, related_name="payments")
    method = models.CharField(max_length=15, choices=PaymentMethod.choices)
    amount = AmountField()
    tendered = AmountField()
    change = AmountField(default=0)
    # Card terminal approval code or bank transfer reference. Never card numbers.
    reference = models.CharField(max_length=60, blank=True)

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name="payment_amount_gt_0"),
            models.CheckConstraint(
                condition=Q(change=F("tendered") - F("amount")), name="payment_change_matches"
            ),
            models.CheckConstraint(condition=Q(change__gte=0), name="payment_change_gte_0"),
            models.CheckConstraint(
                condition=Q(method="cash") | Q(change=0), name="payment_change_only_cash"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.get_method_display()} {self.amount}"


class SaleReturn(UUIDModel):
    """Goods brought back against a completed sale and the refund paid for them."""

    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    number = models.CharField(max_length=40)
    sale = models.ForeignKey(Sale, on_delete=models.PROTECT, related_name="returns")
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="+")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="+")
    session = models.ForeignKey(
        RegisterSession, on_delete=models.PROTECT, null=True, blank=True, related_name="returns"
    )
    reason = models.CharField(max_length=200)
    refund_method = models.CharField(max_length=15, choices=PaymentMethod.choices)
    refund_reference = models.CharField(max_length=60, blank=True)
    refund_total = AmountField()
    idempotency_key = models.CharField(max_length=64)
    request_hash = models.CharField(max_length=64)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint("organization", "number", name="uniq_sale_return_number"),
            models.UniqueConstraint(
                "organization", "idempotency_key", name="uniq_sale_return_idempotency"
            ),
            models.CheckConstraint(condition=Q(refund_total__gte=0), name="return_refund_gte_0"),
        ]

    def __str__(self) -> str:
        return self.number


class Disposition(models.TextChoices):
    PENDING = "pending", "Waiting for inspection"
    RESTOCKED = "restocked", "Back in stock"
    DAMAGED = "damaged", "Damaged"


class SaleReturnLine(UUIDModel):
    sale_return = models.ForeignKey(SaleReturn, on_delete=models.CASCADE, related_name="lines")
    sale_line = models.ForeignKey(SaleLine, on_delete=models.PROTECT, related_name="return_lines")
    quantity = QuantityField()  # in the sale line's unit
    base_quantity = QuantityField()
    amount = AmountField()  # refunded for this line
    serials = models.JSONField(default=list, blank=True)
    # The places the goods went back to (quarantine bucket), like SaleLine.allocations.
    allocations = models.JSONField(default=list, blank=True)
    disposition = models.CharField(
        max_length=10, choices=Disposition.choices, default=Disposition.PENDING
    )
    disposition_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    disposition_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name="return_line_qty_gt_0"),
            models.CheckConstraint(condition=Q(amount__gte=0), name="return_line_amount_gte_0"),
        ]

    def __str__(self) -> str:
        return f"{self.sale_return} {self.sale_line.variant_id}"
