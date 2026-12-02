"""Customers. Phase 2 added what pricing needs (customer groups and the customer's
price type). Phase 8 adds the business profile, contact persons, addresses, payment
terms, credit limits with their change history, and the communication log."""

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.db.models.functions import Upper

from apps.core.decimals import AmountField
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
    # Business profile (Phase 8)
    commercial_registration = models.CharField(max_length=40, blank=True)
    tax_number = models.CharField(max_length=40, blank=True)
    notes = models.TextField(blank=True)
    # Credit (Phase 8). Changed only through ``services.set_credit``, which keeps a
    # history. A limit of zero means the customer buys on account only after paying
    # in advance (or with an approved override).
    payment_terms_days = models.PositiveSmallIntegerField(default=0)
    credit_limit = AmountField(default=0)
    credit_hold = models.BooleanField(default=False)
    credit_hold_reason = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint("organization", Upper("code"), name="uniq_customer_code"),
            models.CheckConstraint(condition=Q(credit_limit__gte=0), name="customer_credit_gte_0"),
            models.CheckConstraint(
                condition=Q(payment_terms_days__lte=365), name="customer_terms_lte_365"
            ),
            models.CheckConstraint(
                condition=Q(credit_hold=False) | ~Q(credit_hold_reason=""),
                name="customer_hold_has_reason",
            ),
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


class CustomerContact(UUIDModel):
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="contacts")
    name = models.CharField(max_length=150)
    position = models.CharField(max_length=100, blank=True)
    phone = models.CharField(max_length=30, blank=True)
    email = models.EmailField(blank=True)
    is_primary = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["-is_primary", "name"]
        constraints = [
            models.UniqueConstraint(
                "customer", condition=Q(is_primary=True), name="uniq_primary_contact"
            ),
        ]

    def __str__(self) -> str:
        return self.name


class AddressKind(models.TextChoices):
    BILLING = "billing", "Billing"
    DELIVERY = "delivery", "Delivery"
    SITE = "site", "Project site"


class CustomerAddress(UUIDModel):
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="addresses")
    label = models.CharField(max_length=100)
    kind = models.CharField(
        max_length=10, choices=AddressKind.choices, default=AddressKind.DELIVERY
    )
    line1 = models.CharField(max_length=200)
    line2 = models.CharField(max_length=200, blank=True)
    area = models.CharField(max_length=100, blank=True)
    city = models.CharField(max_length=100, default="Doha")
    country = models.CharField(max_length=60, default="Qatar")
    notes = models.CharField(max_length=300, blank=True)
    is_default = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["-is_default", "label"]
        constraints = [
            models.UniqueConstraint(
                "customer", condition=Q(is_default=True), name="uniq_default_address"
            ),
        ]

    def __str__(self) -> str:
        return self.label

    def as_text(self) -> str:
        return ", ".join(p for p in (self.line1, self.line2, self.area, self.city) if p)


class CreditChange(UUIDModel):
    """Every change of credit limit, payment terms or hold, with who and why.
    Rows are only added."""

    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="credit_changes")
    credit_limit_before = AmountField()
    credit_limit_after = AmountField()
    terms_before = models.PositiveSmallIntegerField()
    terms_after = models.PositiveSmallIntegerField()
    hold_before = models.BooleanField()
    hold_after = models.BooleanField()
    reason = models.CharField(max_length=300)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        ordering = ["-created_at"]


class CommunicationKind(models.TextChoices):
    CALL = "call", "Phone call"
    EMAIL = "email", "Email"
    VISIT = "visit", "Visit"
    MEETING = "meeting", "Meeting"
    NOTE = "note", "Note"
    REMINDER = "reminder", "Payment reminder"


class Communication(UUIDModel):
    """The customer communication history. Entries are never changed or deleted."""

    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="communications")
    contact = models.ForeignKey(
        CustomerContact, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    kind = models.CharField(max_length=10, choices=CommunicationKind.choices)
    outgoing = models.BooleanField(default=True)
    subject = models.CharField(max_length=200)
    body = models.TextField(blank=True)
    occurred_at = models.DateTimeField()
    follow_up_on = models.DateField(null=True, blank=True)
    # Sent by the system (reminders), not typed by a person.
    automatic = models.BooleanField(default=False)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )

    class Meta:
        ordering = ["-occurred_at"]
        indexes = [models.Index(fields=["customer", "kind", "occurred_at"])]
