"""Suppliers, their contacts and the items they sell us. Purchasing is in ``apps.purchasing``."""

from django.core.validators import MinValueValidator
from django.db import models
from django.db.models.functions import Upper

from apps.catalog.models import ProductVariant, UnitOfMeasure
from apps.core.decimals import FactorField, PriceField
from apps.core.models import UUIDModel
from apps.organizations.models import Organization


class Supplier(UUIDModel):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    code = models.CharField(max_length=20)
    name = models.CharField(max_length=200)
    name_ar = models.CharField(max_length=200, blank=True)
    currency = models.CharField(max_length=3, default="QAR")
    phone = models.CharField(max_length=30, blank=True)
    email = models.EmailField(blank=True)
    address = models.TextField(blank=True)
    tax_number = models.CharField(max_length=40, blank=True)
    payment_terms_days = models.PositiveSmallIntegerField(default=0)
    notes = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint("organization", Upper("code"), name="uniq_supplier_code"),
        ]

    def __str__(self) -> str:
        return self.name


class SupplierContact(UUIDModel):
    supplier = models.ForeignKey(Supplier, on_delete=models.CASCADE, related_name="contacts")
    name = models.CharField(max_length=120)
    role = models.CharField(max_length=80, blank=True)
    phone = models.CharField(max_length=30, blank=True)
    email = models.EmailField(blank=True)
    is_primary = models.BooleanField(default=False)

    class Meta:
        ordering = ["-is_primary", "name"]

    def __str__(self) -> str:
        return self.name


class SupplierProduct(UUIDModel):
    """How a supplier sells one of our variants: their code, pack unit and last cost."""

    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="products")
    variant = models.ForeignKey(
        ProductVariant, on_delete=models.CASCADE, related_name="supplier_products"
    )
    supplier_sku = models.CharField(max_length=60, blank=True)
    purchase_unit = models.ForeignKey(
        UnitOfMeasure, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    # Base units per purchase unit, copied from the conversion when the reference was saved.
    purchase_unit_factor = FactorField(default=1, validators=[MinValueValidator(0)])
    last_cost = PriceField(null=True, blank=True, validators=[MinValueValidator(0)])
    currency = models.CharField(max_length=3, default="QAR")
    lead_time_days = models.PositiveSmallIntegerField(null=True, blank=True)
    is_preferred = models.BooleanField(default=False)

    class Meta:
        ordering = ["-is_preferred", "supplier__name"]
        constraints = [
            models.UniqueConstraint("supplier", "variant", name="uniq_supplier_variant"),
        ]
