"""Warranty policies and claims (Phase 9). See ADR-0014.

A policy's terms never change once created: a product or category is moved to a new
policy from a date instead. Eligibility therefore always uses the policy that covered
the product on the day it was sold, and a claim keeps a snapshot of it.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.catalog.models import Category, Product, ProductVariant
from apps.core.decimals import QuantityField
from apps.core.models import UUIDModel
from apps.inventory.models import SerialNumber
from apps.organizations.models import Branch, Organization, Warehouse


class WarrantyPolicy(UUIDModel):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    code = models.CharField(max_length=30)
    name = models.CharField(max_length=120)
    duration_months = models.PositiveIntegerField()
    terms = models.TextField(help_text="What is covered and what is not; printed on claims")
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        ordering = ["code"]
        constraints = [
            models.UniqueConstraint("organization", "code", name="uniq_warranty_policy_code"),
            models.CheckConstraint(
                condition=Q(duration_months__gte=1, duration_months__lte=240),
                name="warranty_duration_1_240",
            ),
        ]

    def __str__(self) -> str:
        return self.code


class WarrantyAssignment(UUIDModel):
    """Which policy covers a product (or every product in a category) from when."""

    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    policy = models.ForeignKey(
        WarrantyPolicy, on_delete=models.PROTECT, null=True, blank=True, related_name="assignments"
    )  # null: explicitly no warranty from this date
    product = models.ForeignKey(
        Product, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    category = models.ForeignKey(
        Category, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    valid_from = models.DateTimeField()
    valid_to = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        ordering = ["-valid_from"]
        constraints = [
            models.CheckConstraint(
                condition=Q(product__isnull=False, category__isnull=True)
                | Q(product__isnull=True, category__isnull=False),
                name="warranty_assignment_one_target",
            ),
            models.CheckConstraint(
                condition=Q(valid_to__isnull=True) | Q(valid_to__gt=models.F("valid_from")),
                name="warranty_assignment_period",
            ),
            # One current assignment per product and per category.
            models.UniqueConstraint(
                "product",
                condition=Q(valid_to__isnull=True, product__isnull=False),
                name="uniq_current_warranty_product",
            ),
            models.UniqueConstraint(
                "category",
                condition=Q(valid_to__isnull=True, category__isnull=False),
                name="uniq_current_warranty_category",
            ),
        ]


class SourceType(models.TextChoices):
    TILL = "till", "Till sale"
    ONLINE = "online", "Online order"
    INVOICE = "invoice", "Invoice on account"


class ClaimStatus(models.TextChoices):
    RECEIVED = "received", "Received, waiting for inspection"
    INSPECTED = "inspected", "Inspected, waiting for a decision"
    REPAIR = "repair", "Approved: repair"
    REPLACE = "replace", "Approved: replace"
    REJECTED = "rejected", "Rejected"
    COMPLETED = "completed", "Completed"


class WarrantyClaim(UUIDModel):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    number = models.CharField(max_length=40)
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="+")
    status = models.CharField(max_length=10, choices=ClaimStatus.choices)
    source_type = models.CharField(max_length=8, choices=SourceType.choices)
    # The original sale: exactly one of these, matching ``source_type``.
    sale_line = models.ForeignKey(
        "sales.SaleLine", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    online_line = models.ForeignKey(
        "shop.OnlineOrderLine", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    invoice_line = models.ForeignKey(
        "orders.SalesInvoiceLine", on_delete=models.PROTECT, null=True, blank=True,
        related_name="+",
    )  # fmt: skip
    source_number = models.CharField(max_length=40)
    variant = models.ForeignKey(ProductVariant, on_delete=models.PROTECT, related_name="+")
    serial = models.ForeignKey(
        SerialNumber, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    quantity = QuantityField()  # base units
    customer_name = models.CharField(max_length=200)
    customer_phone = models.CharField(max_length=30, blank=True)
    problem = models.TextField()
    purchased_on = models.DateField()
    warranty_ends_on = models.DateField()
    policy = models.ForeignKey(WarrantyPolicy, on_delete=models.PROTECT, related_name="claims")
    # The policy's terms as they were when the goods were sold.
    policy_snapshot = models.JSONField(default=dict)
    inspection_note = models.TextField(blank=True)
    decision_reason = models.CharField(max_length=300, blank=True)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    replacement_warehouse = models.ForeignKey(
        Warehouse, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    replacement_serial = models.CharField(max_length=80, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint("organization", "number", name="uniq_warranty_claim_number"),
            models.CheckConstraint(condition=Q(quantity__gt=0), name="warranty_claim_qty_gt_0"),
            models.CheckConstraint(
                condition=Q(
                    source_type="till",
                    sale_line__isnull=False,
                    online_line__isnull=True,
                    invoice_line__isnull=True,
                )
                | Q(
                    source_type="online",
                    sale_line__isnull=True,
                    online_line__isnull=False,
                    invoice_line__isnull=True,
                )
                | Q(
                    source_type="invoice",
                    sale_line__isnull=True,
                    online_line__isnull=True,
                    invoice_line__isnull=False,
                ),
                name="warranty_claim_one_source",
            ),  # fmt: skip
            models.CheckConstraint(
                condition=Q(warranty_ends_on__gte=models.F("purchased_on")),
                name="warranty_claim_period",
            ),
            models.CheckConstraint(
                condition=~Q(status="rejected") | ~Q(decision_reason=""),
                name="warranty_rejected_has_reason",
            ),
        ]

    def __str__(self) -> str:
        return self.number


class ServiceEntry(UUIDModel):
    """Append-only service history of a claim: every step and note, with who and when."""

    claim = models.ForeignKey(WarrantyClaim, on_delete=models.CASCADE, related_name="history")
    action = models.CharField(max_length=20)
    status = models.CharField(max_length=10, choices=ClaimStatus.choices)
    note = models.TextField(blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        ordering = ["created_at"]
