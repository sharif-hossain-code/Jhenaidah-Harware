"""Price lists. Prices are resolved only by ``apps.pricing.services.resolve_price``.

A price list holds prices for variants in a given unit, with optional quantity
breaks (``min_quantity``) and an optional validity window. Its ``kind`` says
who it applies to:

- ``retail`` / ``wholesale``: everyone whose price type matches.
- ``customer_group``: customers in one group (for example contractors).
- ``customer``: one customer.
- ``promotion``: anyone (or one customer group), used only when it is cheaper.

Any list can be limited to one branch. See ADR-0006 for the resolution order.
"""

from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Upper

from apps.catalog.models import ProductVariant, UnitOfMeasure
from apps.core.decimals import PriceField, QuantityField
from apps.core.models import UUIDModel
from apps.customers.models import Customer, CustomerGroup
from apps.organizations.models import Branch, Organization


class PriceListKind(models.TextChoices):
    RETAIL = "retail", "Retail"
    WHOLESALE = "wholesale", "Wholesale"
    CUSTOMER_GROUP = "customer_group", "Customer group"
    CUSTOMER = "customer", "Customer"
    PROMOTION = "promotion", "Promotion"


class PriceList(UUIDModel):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    code = models.CharField(max_length=30)
    name = models.CharField(max_length=150)
    kind = models.CharField(max_length=16, choices=PriceListKind.choices)
    currency = models.CharField(max_length=3, default="QAR")
    branch = models.ForeignKey(
        Branch, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    customer_group = models.ForeignKey(
        CustomerGroup, on_delete=models.PROTECT, null=True, blank=True, related_name="price_lists"
    )
    customer = models.ForeignKey(
        Customer, on_delete=models.PROTECT, null=True, blank=True, related_name="price_lists"
    )
    # Higher wins among lists of the same kind and branch specificity.
    priority = models.IntegerField(default=0)
    # Business-calendar dates (Asia/Qatar), inclusive. Empty means open-ended.
    valid_from = models.DateField(null=True, blank=True)
    valid_to = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["kind", "-priority", "code"]
        constraints = [
            models.UniqueConstraint("organization", Upper("code"), name="uniq_price_list_code"),
            models.CheckConstraint(
                condition=Q(valid_from__isnull=True)
                | Q(valid_to__isnull=True)
                | Q(valid_to__gte=F("valid_from")),
                name="price_list_valid_range",
            ),
            # The target matches the kind.
            models.CheckConstraint(
                condition=(
                    Q(kind="customer", customer__isnull=False, customer_group__isnull=True)
                    | Q(kind="customer_group", customer_group__isnull=False, customer__isnull=True)
                    | Q(kind="promotion", customer__isnull=True)
                    | Q(
                        kind__in=["retail", "wholesale"],
                        customer__isnull=True,
                        customer_group__isnull=True,
                    )
                ),
                name="price_list_target_matches_kind",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.code} ({self.get_kind_display()})"


class PriceListLine(UUIDModel):
    """Price for ``variant`` per one ``unit`` when buying at least ``min_quantity`` of that unit."""

    price_list = models.ForeignKey(PriceList, on_delete=models.CASCADE, related_name="lines")
    variant = models.ForeignKey(
        ProductVariant, on_delete=models.CASCADE, related_name="price_list_lines"
    )
    unit = models.ForeignKey(UnitOfMeasure, on_delete=models.PROTECT, related_name="+")
    min_quantity = QuantityField(default=0, validators=[MinValueValidator(0)])
    price = PriceField(validators=[MinValueValidator(0)])

    class Meta:
        ordering = ["variant__sku", "unit__code", "min_quantity"]
        constraints = [
            models.UniqueConstraint(
                "price_list", "variant", "unit", "min_quantity", name="uniq_price_list_line"
            ),
            models.CheckConstraint(condition=Q(price__gte=0), name="price_line_non_negative"),
            models.CheckConstraint(
                condition=Q(min_quantity__gte=0), name="price_line_min_qty_non_negative"
            ),
        ]
        indexes = [models.Index(fields=["variant", "unit"])]
