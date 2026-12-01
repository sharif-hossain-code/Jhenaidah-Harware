"""Customers. Phase 2 adds only what pricing needs (customer groups and the
customer's price type); contacts, credit and statements arrive in Phase 8."""

from django.db import models
from django.db.models.functions import Upper

from apps.core.models import UUIDModel
from apps.organizations.models import Organization


class PriceType(models.TextChoices):
    RETAIL = "retail", "Retail"
    WHOLESALE = "wholesale", "Wholesale"


class CustomerGroup(UUIDModel):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    code = models.CharField(max_length=20)
    name = models.CharField(max_length=150)
    price_type = models.CharField(
        max_length=10, choices=PriceType.choices, default=PriceType.RETAIL
    )

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint("organization", Upper("code"), name="uniq_customer_group"),
        ]

    def __str__(self) -> str:
        return self.name


class CustomerType(models.TextChoices):
    RETAIL = "retail", "Retail"
    WHOLESALE = "wholesale", "Wholesale"
    CONTRACTOR = "contractor", "Contractor"
    CONSTRUCTION = "construction", "Construction company"
    CORPORATE = "corporate", "Corporate"


class Customer(UUIDModel):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    code = models.CharField(max_length=20)
    name = models.CharField(max_length=200)
    name_ar = models.CharField(max_length=200, blank=True)
    customer_type = models.CharField(
        max_length=12, choices=CustomerType.choices, default=CustomerType.RETAIL
    )
    group = models.ForeignKey(
        CustomerGroup, on_delete=models.PROTECT, null=True, blank=True, related_name="customers"
    )
    # Overrides the group's price type when set.
    price_type = models.CharField(max_length=10, choices=PriceType.choices, blank=True)
    phone = models.CharField(max_length=30, blank=True)
    email = models.EmailField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint("organization", Upper("code"), name="uniq_customer_code"),
        ]

    def __str__(self) -> str:
        return self.name

    @property
    def effective_price_type(self) -> str:
        if self.price_type:
            return self.price_type
        if self.group_id:
            return self.group.price_type  # type: ignore[union-attr]
        if self.customer_type == CustomerType.RETAIL:
            return PriceType.RETAIL
        return PriceType.WHOLESALE
