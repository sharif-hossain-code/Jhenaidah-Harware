"""Procurement: purchase requests, purchase orders, goods receipts, supplier invoices
and supplier returns. Receiving and returning post stock movements through
``apps.inventory.services``; nothing here changes stock directly. See ADR-0007.

Purchase order quantities are in the line's purchase unit (``factor`` base units
each, copied from the product's conversion when the line was written). Prices are
in the order's currency; ``exchange_rate`` turns them into the organization's
currency for landed cost.
"""

from typing import Any

from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Upper

from apps.catalog.models import ProductVariant, UnitOfMeasure
from apps.core.decimals import FactorField, PriceField, QuantityField
from apps.core.models import UUIDModel
from apps.inventory.models import Lot
from apps.organizations.models import Organization, StockLocation, Warehouse
from apps.suppliers.models import Supplier

MoneyField = PriceField  # document money keeps 4 places; totals are shown rounded to 2


class PurchasingPolicy(models.Model):
    """Organization-wide purchasing rules."""

    organization = models.OneToOneField(
        Organization, on_delete=models.CASCADE, primary_key=True, related_name="+"
    )
    # Orders above this total (organization currency) need approval.
    approval_threshold = PriceField(default=5000)
    # Invoice unit price may differ from the order by this much before it is flagged.
    price_tolerance_percent = models.DecimalField(max_digits=5, decimal_places=2, default=2)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"Purchasing policy (threshold {self.approval_threshold})"


class RequestStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    SUBMITTED = "submitted", "Waiting for approval"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"
    ORDERED = "ordered", "Ordered"
    CANCELLED = "cancelled", "Cancelled"


class PurchaseRequest(UUIDModel):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    number = models.CharField(max_length=30)
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="+")
    status = models.CharField(
        max_length=10, choices=RequestStatus.choices, default=RequestStatus.DRAFT
    )
    needed_by = models.DateField(null=True, blank=True)
    note = models.CharField(max_length=255, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="+"
    )
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    purchase_order = models.ForeignKey(
        "PurchaseOrder", on_delete=models.PROTECT, null=True, blank=True, related_name="requests"
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint("organization", "number", name="uniq_pr_number"),
        ]


class PurchaseRequestLine(UUIDModel):
    request = models.ForeignKey(PurchaseRequest, on_delete=models.CASCADE, related_name="lines")
    variant = models.ForeignKey(ProductVariant, on_delete=models.PROTECT, related_name="+")
    quantity = QuantityField()  # base units
    note = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name="pr_line_qty_positive"),
        ]


class OrderStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    PENDING_APPROVAL = "pending_approval", "Waiting for approval"
    APPROVED = "approved", "Approved"
    PARTIALLY_RECEIVED = "partially_received", "Partially received"
    RECEIVED = "received", "Received"
    CLOSED = "closed", "Closed short"
    CANCELLED = "cancelled", "Cancelled"


class PurchaseOrder(UUIDModel):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    number = models.CharField(max_length=30)
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="orders")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="+")
    status = models.CharField(max_length=20, choices=OrderStatus.choices, default=OrderStatus.DRAFT)
    currency = models.CharField(max_length=3, default="QAR")
    # Organization currency per one unit of ``currency``.
    exchange_rate = FactorField(default=1)
    expected_date = models.DateField(null=True, blank=True)
    supplier_reference = models.CharField(max_length=60, blank=True)
    note = models.CharField(max_length=255, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="+"
    )
    submitted_at = models.DateTimeField(null=True, blank=True)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    # True when the total was within the approval threshold.
    auto_approved = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint("organization", "number", name="uniq_po_number"),
            models.CheckConstraint(condition=Q(exchange_rate__gt=0), name="po_rate_positive"),
        ]

    def __str__(self) -> str:
        return self.number


class PurchaseOrderLine(UUIDModel):
    order = models.ForeignKey(PurchaseOrder, on_delete=models.CASCADE, related_name="lines")
    variant = models.ForeignKey(ProductVariant, on_delete=models.PROTECT, related_name="+")
    unit = models.ForeignKey(UnitOfMeasure, on_delete=models.PROTECT, related_name="+")
    factor = FactorField()  # base units per ``unit``
    quantity = QuantityField()  # in ``unit``
    unit_price = PriceField()  # per ``unit``, order currency, before discount
    discount_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    received_quantity = QuantityField(default=0)  # accepted into stock
    rejected_quantity = QuantityField(default=0)  # refused at the door
    note = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name="po_line_qty_positive"),
            models.CheckConstraint(condition=Q(unit_price__gte=0), name="po_line_price_gte_0"),
            models.CheckConstraint(
                condition=Q(discount_percent__gte=0, discount_percent__lte=100),
                name="po_line_discount_range",
            ),
            # No over-receipt, whatever the code does.
            models.CheckConstraint(
                condition=Q(received_quantity__lte=F("quantity")), name="po_line_no_over_receipt"
            ),
            models.CheckConstraint(
                condition=Q(received_quantity__gte=0, rejected_quantity__gte=0),
                name="po_line_received_gte_0",
            ),
        ]

    @property
    def outstanding_quantity(self) -> Any:
        if self.order.status in (OrderStatus.CLOSED, OrderStatus.CANCELLED):
            return 0
        return self.quantity - self.received_quantity


class GoodsReceipt(UUIDModel):
    """Goods received against a purchase order. Posted when saved."""

    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    number = models.CharField(max_length=30)
    purchase_order = models.ForeignKey(
        PurchaseOrder, on_delete=models.PROTECT, related_name="receipts"
    )
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="+")
    location = models.ForeignKey(StockLocation, on_delete=models.PROTECT, related_name="+")
    delivery_note = models.CharField(max_length=60, blank=True)
    # Freight and other landed costs for this delivery, organization currency.
    freight = MoneyField(default=0)
    note = models.CharField(max_length=255, blank=True)
    received_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="+"
    )
    received_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint("organization", "number", name="uniq_grn_number"),
            models.CheckConstraint(condition=Q(freight__gte=0), name="grn_freight_gte_0"),
        ]


class GoodsReceiptLine(UUIDModel):
    receipt = models.ForeignKey(GoodsReceipt, on_delete=models.CASCADE, related_name="lines")
    order_line = models.ForeignKey(
        PurchaseOrderLine, on_delete=models.PROTECT, related_name="receipt_lines"
    )
    quantity = QuantityField(default=0)  # accepted, order unit
    rejected_quantity = QuantityField(default=0)  # order unit
    rejection_reason = models.CharField(max_length=255, blank=True)
    lot = models.ForeignKey(Lot, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    serials = models.JSONField(default=list, blank=True)
    base_quantity = QuantityField(default=0)
    # Landed cost per base unit (price after discount, converted, plus freight share).
    landed_unit_cost = PriceField(default=0)
    value = MoneyField(default=0)

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gte=0, rejected_quantity__gte=0)
                & (Q(quantity__gt=0) | Q(rejected_quantity__gt=0)),
                name="grn_line_has_quantity",
            ),
        ]


class InvoiceStatus(models.TextChoices):
    MATCHED = "matched", "Matched"
    MISMATCH = "mismatch", "Does not match"
    ACCEPTED = "accepted", "Accepted with differences"
    CANCELLED = "cancelled", "Cancelled"


class SupplierInvoice(UUIDModel):
    """A supplier's bill, three-way matched against the order and what was received."""

    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    number = models.CharField(max_length=30)
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="invoices")
    purchase_order = models.ForeignKey(
        PurchaseOrder, on_delete=models.PROTECT, related_name="invoices"
    )
    supplier_invoice_number = models.CharField(max_length=60)
    invoice_date = models.DateField()
    due_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=InvoiceStatus.choices)
    total = MoneyField(default=0)  # order currency
    mismatches = models.JSONField(default=list, blank=True)
    note = models.CharField(max_length=255, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="+"
    )
    accepted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint("organization", "number", name="uniq_sinv_number"),
            # The same supplier bill cannot be entered twice.
            models.UniqueConstraint(
                "supplier",
                Upper("supplier_invoice_number"),
                condition=~Q(status="cancelled"),
                name="uniq_supplier_bill",
            ),  # fmt: skip
        ]


class SupplierInvoiceLine(UUIDModel):
    invoice = models.ForeignKey(SupplierInvoice, on_delete=models.CASCADE, related_name="lines")
    order_line = models.ForeignKey(
        PurchaseOrderLine, on_delete=models.PROTECT, related_name="invoice_lines"
    )
    quantity = QuantityField()  # order unit
    unit_price = PriceField()  # order currency, after discount

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name="sinv_line_qty_positive"),
            models.CheckConstraint(condition=Q(unit_price__gte=0), name="sinv_line_price_gte_0"),
        ]


class SupplierReturn(UUIDModel):
    """Stock sent back to a supplier. Posted when saved, at average cost."""

    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    number = models.CharField(max_length=30)
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="returns")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="+")
    purchase_order = models.ForeignKey(
        PurchaseOrder, on_delete=models.PROTECT, null=True, blank=True, related_name="returns"
    )
    reason = models.CharField(max_length=255)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="+"
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint("organization", "number", name="uniq_return_number"),
        ]


class SupplierReturnLine(UUIDModel):
    supplier_return = models.ForeignKey(
        SupplierReturn, on_delete=models.CASCADE, related_name="lines"
    )
    variant = models.ForeignKey(ProductVariant, on_delete=models.PROTECT, related_name="+")
    location = models.ForeignKey(StockLocation, on_delete=models.PROTECT, related_name="+")
    lot = models.ForeignKey(Lot, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    quantity = QuantityField()  # base units
    serials = models.JSONField(default=list, blank=True)
    unit_cost = PriceField(default=0)
    value = MoneyField(default=0)

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name="return_line_qty_positive"),
        ]
