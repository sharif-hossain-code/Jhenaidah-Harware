"""Product catalogue: taxonomy, units of measure, products and their variants.

A *product* is what customers recognise ("Ceramic floor tile 60x60 Beige").
A *variant* is the sellable, stockable item with its own SKU (a product with
no options has exactly one variant). Stock, prices and barcodes always refer
to a variant. See ADR-0006.
"""

from typing import Any

from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower, Upper
from django.utils.text import slugify

from apps.core.decimals import FactorField, PriceField, QuantityField
from apps.core.models import UUIDModel
from apps.organizations.models import Organization


class Category(UUIDModel):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    parent = models.ForeignKey(
        "self", on_delete=models.PROTECT, null=True, blank=True, related_name="children"
    )
    name = models.CharField(max_length=150)
    name_ar = models.CharField(max_length=150, blank=True)
    slug = models.SlugField(max_length=160)
    sort_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["sort_order", "name"]
        verbose_name_plural = "categories"
        constraints = [
            models.UniqueConstraint("organization", "slug", name="uniq_category_slug_per_org"),
        ]

    def __str__(self) -> str:
        return self.name

    def ancestors(self) -> list["Category"]:
        chain: list[Category] = []
        node = self.parent
        while node is not None:
            chain.append(node)
            node = node.parent
        return chain


class Brand(UUIDModel):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    name = models.CharField(max_length=150)
    name_ar = models.CharField(max_length=150, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint("organization", Lower("name"), name="uniq_brand_name_per_org"),
        ]

    def __str__(self) -> str:
        return self.name


class UnitDimension(models.TextChoices):
    COUNT = "count", "Count"
    LENGTH = "length", "Length"
    AREA = "area", "Area"
    VOLUME = "volume", "Volume"
    WEIGHT = "weight", "Weight"


class UnitOfMeasure(UUIDModel):
    """A unit such as ``pc``, ``bag``, ``m``, ``m2``, ``m3``, ``l``, ``kg``, ``box``, ``roll``.

    How many base units one of these represents is product-specific and lives
    in ``UnitConversion``: a box of tiles is 1.44 m² for one tile and 1.08 m²
    for another.
    """

    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    code = models.CharField(max_length=20)
    name = models.CharField(max_length=60)
    name_ar = models.CharField(max_length=60, blank=True)
    dimension = models.CharField(max_length=10, choices=UnitDimension.choices)
    # Decimal places allowed when entering quantities in this unit (0 for pieces).
    decimal_places = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["code"]
        constraints = [
            models.UniqueConstraint("organization", Lower("code"), name="uniq_uom_code_per_org"),
            models.CheckConstraint(condition=Q(decimal_places__lte=4), name="uom_max_4_places"),
        ]

    def __str__(self) -> str:
        return self.code


class ProductType(models.TextChoices):
    STOCKED = "stocked", "Stocked item"
    NON_STOCKED = "non_stocked", "Non-stocked item"
    SERVICE = "service", "Service"


class Tracking(models.TextChoices):
    NONE = "none", "Not tracked"
    LOT = "lot", "By lot or batch"
    SERIAL = "serial", "By serial number"


class Product(UUIDModel):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    name = models.CharField(max_length=200)
    name_ar = models.CharField(max_length=200, blank=True)
    description = models.TextField(blank=True)
    description_ar = models.TextField(blank=True)
    category = models.ForeignKey(
        Category, on_delete=models.PROTECT, null=True, blank=True, related_name="products"
    )
    brand = models.ForeignKey(
        Brand, on_delete=models.PROTECT, null=True, blank=True, related_name="products"
    )
    product_type = models.CharField(
        max_length=12, choices=ProductType.choices, default=ProductType.STOCKED
    )
    # The unit stock is counted in. Fixed once the product has stock or sales.
    base_unit = models.ForeignKey(UnitOfMeasure, on_delete=models.PROTECT, related_name="+")
    warranty_months = models.PositiveSmallIntegerField(default=0)
    # Lot/serial tracking; fixed once the product has stock movements.
    tracking = models.CharField(max_length=6, choices=Tracking.choices, default=Tracking.NONE)
    is_active = models.BooleanField(default=True)
    # Online store (Phase 5): shown in the storefront only when ``sell_online`` is set.
    sell_online = models.BooleanField(default=False)
    slug = models.SlugField(max_length=220, blank=True)

    class Meta:
        ordering = ["name"]
        indexes = [models.Index(fields=["organization", "is_active"])]
        constraints = [
            models.UniqueConstraint(
                "organization", "slug", condition=~models.Q(slug=""), name="uniq_product_slug"
            ),
        ]

    def __str__(self) -> str:
        return self.name

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self.slug and self.name:
            self.slug = unique_product_slug(self)
            if kwargs.get("update_fields") is not None:
                kwargs["update_fields"] = {*kwargs["update_fields"], "slug"}
        super().save(*args, **kwargs)


def unique_product_slug(product: Product) -> str:
    """A URL name from the product name, unique in the organization (``-2``, ``-3``…)."""
    base = slugify(product.name)[:200] or "product"
    taken = set(
        Product.objects.filter(organization_id=product.organization_id, slug__startswith=base)
        .exclude(pk=product.pk)
        .values_list("slug", flat=True)
    )
    slug, n = base, 1
    while slug in taken:
        n += 1
        slug = f"{base}-{n}"
    return slug


class ProductVariant(UUIDModel):
    """The sellable/stockable item. Reference prices are per *base unit*."""

    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="variants")
    sku = models.CharField(max_length=60)
    # e.g. {"colour": "Beige", "size": "60x60"}; empty for single-variant products
    attributes = models.JSONField(default=dict, blank=True)
    weight_kg = models.DecimalField(
        max_digits=12, decimal_places=3, null=True, blank=True, validators=[MinValueValidator(0)]
    )
    length_cm = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    width_cm = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    height_cm = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    # Reference prices (per base unit). Price lists override them; see apps.pricing.
    purchase_price = PriceField(null=True, blank=True, validators=[MinValueValidator(0)])
    standard_cost = PriceField(null=True, blank=True, validators=[MinValueValidator(0)])
    retail_price = PriceField(null=True, blank=True, validators=[MinValueValidator(0)])
    wholesale_price = PriceField(null=True, blank=True, validators=[MinValueValidator(0)])
    minimum_price = PriceField(null=True, blank=True, validators=[MinValueValidator(0)])
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["sku"]
        constraints = [
            # Section 8: organization + SKU is unique (case-insensitive).
            models.UniqueConstraint("organization", Upper("sku"), name="uniq_sku_per_org"),
            models.CheckConstraint(
                condition=Q(retail_price__gte=0) | Q(retail_price__isnull=True),
                name="variant_retail_price_non_negative",
            ),
        ]

    def __str__(self) -> str:
        return self.sku

    @property
    def display_name(self) -> str:
        suffix = " / ".join(str(v) for v in self.attributes.values())
        return f"{self.product.name} {suffix}".strip()


class Barcode(UUIDModel):
    """A scannable code for a variant, optionally for a pack unit (a box barcode).

    Barcode policy (DATABASE_CONSTRAINTS.md): a barcode is unique within an
    organization, so a scan always resolves to exactly one variant and unit.
    """

    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    variant = models.ForeignKey(ProductVariant, on_delete=models.CASCADE, related_name="barcodes")
    code = models.CharField(max_length=64)
    unit = models.ForeignKey(
        UnitOfMeasure, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )

    class Meta:
        ordering = ["code"]
        constraints = [
            models.UniqueConstraint("organization", "code", name="uniq_barcode_per_org"),
        ]

    def __str__(self) -> str:
        return self.code


class UnitConversion(UUIDModel):
    """``1 unit = factor × product.base_unit``. For example 1 box = 1.44 m².

    Conversions are never edited: the factor is fixed when created. To change
    a pack size, deactivate the old conversion and add a new one. Documents
    will store the factor they used, so history never shifts (ADR-0006).
    """

    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="conversions")
    unit = models.ForeignKey(UnitOfMeasure, on_delete=models.PROTECT, related_name="+")
    factor = FactorField(validators=[MinValueValidator(0)])
    can_sell = models.BooleanField(default=True)
    can_purchase = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["unit__code"]
        constraints = [
            models.CheckConstraint(condition=Q(factor__gt=0), name="conversion_factor_positive"),
            # Only one active conversion per unit at a time.
            models.UniqueConstraint(
                "product", "unit", condition=Q(is_active=True), name="uniq_active_conversion"
            ),
        ]

    def __str__(self) -> str:
        return f"1 {self.unit.code} = {self.factor} {self.product.base_unit.code}"


class ProductSpecification(UUIDModel):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="specifications")
    name = models.CharField(max_length=100)
    name_ar = models.CharField(max_length=100, blank=True)
    value = models.CharField(max_length=255)
    value_ar = models.CharField(max_length=255, blank=True)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "name"]


class MediaKind(models.TextChoices):
    IMAGE = "image", "Image"
    DOCUMENT = "document", "Document"


class ProductMedia(UUIDModel):
    """Image or document *metadata*. Files live in object storage (Phase 2 stores
    an HTTPS URL; managed uploads arrive with object-storage configuration)."""

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="media")
    kind = models.CharField(max_length=10, choices=MediaKind.choices)
    url = models.URLField(max_length=500)
    title = models.CharField(max_length=200, blank=True)
    alt_text = models.CharField(max_length=200, blank=True)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["kind", "sort_order"]


__all__ = [
    "Barcode",
    "Brand",
    "Category",
    "MediaKind",
    "Product",
    "ProductMedia",
    "ProductSpecification",
    "ProductType",
    "ProductVariant",
    "QuantityField",
    "Tracking",
    "UnitConversion",
    "UnitDimension",
    "UnitOfMeasure",
]
