"""Quotations, sales orders and invoices on account (Phase 8).

A quotation keeps the prices it was given (each line stores the pricing engine's
snapshot). An accepted quotation becomes one sales order with the same lines and
prices. Confirming an order checks the customer's credit and reserves stock;
invoicing issues the stock and records what the customer owes. See ADR-0012.
"""

from __future__ import annotations

from typing import Any

from django.conf import settings
from django.db import models
from django.db.models import F, Q

from apps.catalog.models import ProductVariant, UnitOfMeasure
from apps.core.decimals import AmountField, FactorField, PriceField, QuantityField
from apps.core.models import UUIDModel
from apps.customers.models import Customer, CustomerAddress, CustomerContact
from apps.organizations.models import Branch, Organization, Warehouse
from apps.sales.models import Disposition

USER = settings.AUTH_USER_MODEL


def _user() -> Any:
    return models.ForeignKey(
        USER, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )


class QuotationStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    PENDING_APPROVAL = "pending_approval", "Waiting for approval"
    APPROVED = "approved", "Approved"
    ACCEPTED = "accepted", "Accepted by the customer"
    REJECTED = "rejected", "Rejected"
    CONVERTED = "converted", "Converted to an order"
    CANCELLED = "cancelled", "Cancelled"


class _Document(UUIDModel):
    """What quotations and orders share: who, where, terms and totals."""

    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="+")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="+")
    number = models.CharField(max_length=40)
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="+")
    contact = models.ForeignKey(
        CustomerContact, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    address = models.ForeignKey(
        CustomerAddress, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    # Copied when the document is made, so a later edit of the customer's records
    # does not change what was quoted or sold.
    customer_name = models.CharField(max_length=200)
    address_text = models.CharField(max_length=500, blank=True)
    project_name = models.CharField(max_length=200, blank=True)
    customer_reference = models.CharField(max_length=60, blank=True)
    payment_terms_days = models.PositiveSmallIntegerField(default=0)
    terms = models.TextField(blank=True)
    note = models.CharField(max_length=500, blank=True)
    currency = models.CharField(max_length=3)
    subtotal = AmountField(default=0)  # at the resolved (list) prices
    discount_total = AmountField(default=0)
    total = AmountField(default=0)
    created_by = _user()

    class Meta:
        abstract = True


class Quotation(_Document):
    status = models.CharField(
        max_length=20, choices=QuotationStatus.choices, default=QuotationStatus.DRAFT
    )
    valid_until = models.DateField()
    # A line priced below what its maker may give needs approval before it is sent.
    needs_approval = models.BooleanField(default=False)
    submitted_at = models.DateTimeField(null=True, blank=True)
    submitted_by = _user()
    approved_at = models.DateTimeField(null=True, blank=True)
    approved_by = _user()
    approval_note = models.CharField(max_length=300, blank=True)
    rejected_reason = models.CharField(max_length=300, blank=True)
    accepted_at = models.DateTimeField(null=True, blank=True)
    accepted_by = _user()
    cancelled_reason = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint("organization", "number", name="uniq_quotation_number"),
            models.CheckConstraint(
                condition=Q(subtotal__gte=0, total__gte=0, discount_total__gte=0)
                & Q(total=F("subtotal") - F("discount_total")),
                name="quotation_totals",
            ),
            models.CheckConstraint(
                condition=~Q(status__in=["approved", "accepted", "converted"])
                | Q(approved_at__isnull=False),
                name="quotation_approved_has_time",
            ),
        ]

    def __str__(self) -> str:
        return self.number


class _Line(UUIDModel):
    line_no = models.PositiveIntegerField()
    variant = models.ForeignKey(ProductVariant, on_delete=models.PROTECT, related_name="+")
    unit = models.ForeignKey(UnitOfMeasure, on_delete=models.PROTECT, related_name="+")
    description = models.CharField(max_length=250)
    quantity = QuantityField()
    factor = FactorField()
    base_quantity = QuantityField()
    resolved_unit_price = PriceField()  # the price list's price
    unit_price = PriceField()  # what is charged
    line_total = AmountField()
    price_snapshot = models.JSONField(default=dict)

    class Meta:
        abstract = True


class QuotationLine(_Line):
    quotation = models.ForeignKey(Quotation, on_delete=models.CASCADE, related_name="lines")
    needs_approval = models.BooleanField(default=False)

    class Meta:
        ordering = ["line_no"]
        constraints = [
            models.UniqueConstraint("quotation", "line_no", name="uniq_quotation_line_no"),
            models.CheckConstraint(condition=Q(quantity__gt=0), name="quotation_line_qty_gt_0"),
            models.CheckConstraint(
                condition=Q(unit_price__gte=0), name="quotation_line_price_gte_0"
            ),
        ]


class OrderStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    CONFIRMED = "confirmed", "Confirmed"
    PARTLY_INVOICED = "partly_invoiced", "Partly invoiced"
    INVOICED = "invoiced", "Invoiced"
    CANCELLED = "cancelled", "Cancelled"


OPEN_ORDER_STATUSES = (OrderStatus.CONFIRMED, OrderStatus.PARTLY_INVOICED)


class CreditOverride(UUIDModel):
    """A permitted confirmation beyond the customer's credit. Rows are only added."""

    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="+")
    credit_limit = AmountField()
    exposure = AmountField()  # before this order
    order_amount = AmountField()
    on_hold = models.BooleanField()
    reason = models.CharField(max_length=300)
    approved_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["-created_at"]


class SalesOrder(_Document):
    status = models.CharField(max_length=20, choices=OrderStatus.choices, default=OrderStatus.DRAFT)
    quotation = models.OneToOneField(
        Quotation, on_delete=models.PROTECT, null=True, blank=True, related_name="sales_order"
    )
    invoiced_total = AmountField(default=0)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    confirmed_by = _user()
    credit_override = models.OneToOneField(
        CreditOverride, on_delete=models.PROTECT, null=True, blank=True, related_name="order"
    )
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancelled_by = _user()
    cancelled_reason = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint("organization", "number", name="uniq_sales_order_number"),
            models.CheckConstraint(
                condition=Q(subtotal__gte=0, total__gte=0, discount_total__gte=0)
                & Q(total=F("subtotal") - F("discount_total")),
                name="sales_order_totals",
            ),
            models.CheckConstraint(
                condition=Q(invoiced_total__gte=0, invoiced_total__lte=F("total")),
                name="sales_order_invoiced_lte_total",
            ),
            models.CheckConstraint(
                condition=Q(status="draft")
                | Q(status="cancelled", confirmed_at__isnull=True)
                | Q(confirmed_at__isnull=False),
                name="sales_order_confirmed_has_time",
            ),
        ]

    def __str__(self) -> str:
        return self.number


class SalesOrderLine(_Line):
    order = models.ForeignKey(SalesOrder, on_delete=models.CASCADE, related_name="lines")
    quotation_line = models.OneToOneField(
        QuotationLine, on_delete=models.PROTECT, null=True, blank=True, related_name="order_line"
    )
    invoiced_quantity = QuantityField(default=0)  # in the line's unit
    invoiced_amount = AmountField(default=0)
    # Reservations, as on online order lines.
    allocations = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["line_no"]
        constraints = [
            models.UniqueConstraint("order", "line_no", name="uniq_sales_order_line_no"),
            models.CheckConstraint(condition=Q(quantity__gt=0), name="sales_order_line_qty_gt_0"),
            models.CheckConstraint(
                condition=Q(unit_price__gte=0), name="sales_order_line_price_gte_0"
            ),
            models.CheckConstraint(
                condition=Q(invoiced_quantity__gte=0, invoiced_quantity__lte=F("quantity"))
                & Q(invoiced_amount__gte=0, invoiced_amount__lte=F("line_total")),
                name="sales_order_line_invoiced_lte_ordered",
            ),
        ]


class SalesInvoice(UUIDModel):
    """Goods handed over on account. Never changed after it is made."""

    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="+")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="+")
    order = models.ForeignKey(SalesOrder, on_delete=models.PROTECT, related_name="invoices")
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="+")
    number = models.CharField(max_length=40)
    date = models.DateField()
    due_date = models.DateField()
    currency = models.CharField(max_length=3)
    subtotal = AmountField()
    discount_total = AmountField()
    total = AmountField()
    credited_total = AmountField(default=0)
    note = models.CharField(max_length=300, blank=True)
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["-date", "-created_at"]
        constraints = [
            models.UniqueConstraint("organization", "number", name="uniq_sales_invoice_number"),
            models.CheckConstraint(
                condition=Q(credited_total__gte=0, credited_total__lte=F("total")),
                name="sales_invoice_credited_lte_total",
            ),
            models.CheckConstraint(
                condition=Q(total__gt=0, discount_total__gte=0)
                & Q(total=F("subtotal") - F("discount_total")),
                name="sales_invoice_totals",
            ),
            models.CheckConstraint(
                condition=Q(due_date__gte=F("date")), name="sales_invoice_due_after_date"
            ),
        ]

    def __str__(self) -> str:
        return self.number


class SalesInvoiceLine(UUIDModel):
    invoice = models.ForeignKey(SalesInvoice, on_delete=models.CASCADE, related_name="lines")
    order_line = models.ForeignKey(SalesOrderLine, on_delete=models.PROTECT, related_name="+")
    quantity = QuantityField()
    base_quantity = QuantityField()
    unit_price = PriceField()
    resolved_amount = AmountField()  # at list price
    line_total = AmountField()
    credited_quantity = QuantityField(default=0)
    credited_amount = AmountField(default=0)

    class Meta:
        ordering = ["order_line__line_no"]
        constraints = [
            models.UniqueConstraint("invoice", "order_line", name="uniq_invoice_order_line"),
            models.CheckConstraint(condition=Q(quantity__gt=0), name="invoice_line_qty_gt_0"),
            models.CheckConstraint(
                condition=Q(credited_quantity__gte=0, credited_quantity__lte=F("quantity")),
                name="invoice_line_credited_lte_qty",
            ),
            models.CheckConstraint(
                condition=Q(credited_amount__gte=0, credited_amount__lte=F("line_total")),
                name="invoice_line_credited_lte_total",
            ),
        ]


class SalesCreditNote(UUIDModel):
    """Takes back all or part of a sales invoice: the customer owes less, and goods
    that came back in good condition return to stock at the cost they left with."""

    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="+")
    invoice = models.ForeignKey(SalesInvoice, on_delete=models.PROTECT, related_name="credit_notes")
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="+")
    number = models.CharField(max_length=40)
    date = models.DateField()
    reason = models.CharField(max_length=300)
    total = AmountField()
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["-date", "-created_at"]
        constraints = [
            models.UniqueConstraint("organization", "number", name="uniq_credit_note_number"),
            models.CheckConstraint(condition=Q(total__gt=0), name="credit_note_total_gt_0"),
        ]

    def __str__(self) -> str:
        return self.number


class SalesCreditNoteLine(UUIDModel):
    credit_note = models.ForeignKey(SalesCreditNote, on_delete=models.CASCADE, related_name="lines")
    invoice_line = models.ForeignKey(
        SalesInvoiceLine, on_delete=models.PROTECT, related_name="credit_lines"
    )
    quantity = QuantityField()
    base_quantity = QuantityField()
    amount = AmountField()
    restocked = models.BooleanField(default=False)
    # Where the goods went back to (quarantine bucket), like SaleReturnLine.allocations.
    allocations = models.JSONField(default=list, blank=True)
    # Goods that came back wait in quarantine until inspected: blank when nothing came back.
    disposition = models.CharField(max_length=10, choices=Disposition.choices, blank=True)
    disposition_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    disposition_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                "credit_note", "invoice_line", name="uniq_credit_note_invoice_line"
            ),
            models.CheckConstraint(
                condition=Q(restocked=False, disposition="")
                | Q(restocked=True, disposition__in=["pending", "restocked", "damaged"]),
                name="credit_line_disposition_when_restocked",
            ),
            models.CheckConstraint(condition=Q(quantity__gt=0), name="credit_line_qty_gt_0"),
            models.CheckConstraint(condition=Q(amount__gte=0), name="credit_line_amount_gte_0"),
        ]
