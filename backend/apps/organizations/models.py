from django.db import models
from django.db.models.functions import Upper

from apps.core.models import UUIDModel


class Organization(UUIDModel):
    """The business. One organization initially; every scoped record points to one."""

    name = models.CharField(max_length=200)
    name_ar = models.CharField(max_length=200, blank=True)
    slug = models.SlugField(max_length=60, unique=True)
    country = models.CharField(max_length=2, default="QA")
    currency = models.CharField(max_length=3, default="QAR")
    time_zone = models.CharField(max_length=64, default="Asia/Qatar")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class Branch(UUIDModel):
    organization = models.ForeignKey(
        Organization, on_delete=models.PROTECT, related_name="branches"
    )
    code = models.CharField(max_length=20)
    name = models.CharField(max_length=200)
    name_ar = models.CharField(max_length=200, blank=True)
    phone = models.CharField(max_length=30, blank=True)
    email = models.EmailField(blank=True)
    address = models.TextField(blank=True)
    address_ar = models.TextField(blank=True)
    # Printed at the foot of till receipts, e.g. the refund and exchange terms.
    receipt_footer = models.TextField(blank=True)
    receipt_footer_ar = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["code"]
        verbose_name_plural = "branches"
        constraints = [
            models.UniqueConstraint("organization", Upper("code"), name="uniq_branch_code_per_org"),
        ]

    def __str__(self) -> str:
        return f"{self.code} {self.name}"


class Warehouse(UUIDModel):
    """A stock-holding site. Usually belongs to a branch; a central warehouse may not."""

    organization = models.ForeignKey(
        Organization, on_delete=models.PROTECT, related_name="warehouses"
    )
    branch = models.ForeignKey(
        Branch, on_delete=models.PROTECT, related_name="warehouses", null=True, blank=True
    )
    code = models.CharField(max_length=20)
    name = models.CharField(max_length=200)
    name_ar = models.CharField(max_length=200, blank=True)
    address = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["code"]
        constraints = [
            models.UniqueConstraint(
                "organization", Upper("code"), name="uniq_warehouse_code_per_org"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.code} {self.name}"


class StockLocation(UUIDModel):
    """A bin, rack or yard area inside a warehouse."""

    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="locations")
    code = models.CharField(max_length=40)
    name = models.CharField(max_length=200)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["code"]
        constraints = [
            models.UniqueConstraint(
                "warehouse", Upper("code"), name="uniq_location_code_per_warehouse"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.warehouse.code}/{self.code}"


class DocumentSequence(models.Model):
    """Next number for a document type (``PO``, ``GRN``, ``TRF``…) in one organization.

    Numbers are taken with a row lock (``apps.organizations.numbering``), so two
    documents never share a number. A rolled-back transaction gives its number back.
    """

    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    # Till prefixes hold the branch code (up to 20 characters), e.g. ``INV-DOH-HARAJ``.
    prefix = models.CharField(max_length=30)
    next_value = models.PositiveIntegerField(default=1)

    class Meta:
        constraints = [
            models.UniqueConstraint("organization", "prefix", name="uniq_sequence_per_org"),
        ]

    def __str__(self) -> str:
        return f"{self.prefix}:{self.next_value}"
