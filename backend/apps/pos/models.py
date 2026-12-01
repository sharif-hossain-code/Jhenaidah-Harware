"""Point of sale: registers, register sessions (a cashier's shift at one till) and
cash paid in or out of the drawer. Sales live in ``apps.sales``; a session's cash
reconciliation reads their payments. See ADR-0008."""

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.db.models.functions import Upper
from django.utils import timezone

from apps.core.decimals import AmountField
from apps.core.models import UUIDModel
from apps.organizations.models import Branch, Organization, Warehouse


class Register(UUIDModel):
    """A till. It sells from one warehouse of its branch."""

    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="registers")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="+")
    code = models.CharField(max_length=20)
    name = models.CharField(max_length=100)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["code"]
        constraints = [
            models.UniqueConstraint("organization", Upper("code"), name="uniq_register_code"),
        ]

    def __str__(self) -> str:
        return self.code


class SessionStatus(models.TextChoices):
    OPEN = "open", "Open"
    CLOSED = "closed", "Closed"


class RegisterSession(UUIDModel):
    """One cashier's shift at one register, from opening float to cash count."""

    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    number = models.CharField(max_length=30)
    register = models.ForeignKey(Register, on_delete=models.PROTECT, related_name="sessions")
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="+")
    status = models.CharField(
        max_length=10, choices=SessionStatus.choices, default=SessionStatus.OPEN
    )
    opened_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    opened_at = models.DateTimeField(default=timezone.now)
    opening_float = AmountField()
    closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    closed_at = models.DateTimeField(null=True, blank=True)
    # Filled when the session closes; the report recomputes them from records.
    expected_cash = AmountField(null=True, blank=True)
    counted_cash = AmountField(null=True, blank=True)
    difference = AmountField(null=True, blank=True)
    closing_note = models.TextField(blank=True)

    class Meta:
        ordering = ["-opened_at"]
        constraints = [
            models.UniqueConstraint("organization", "number", name="uniq_session_number"),
            # One open session per register, and one per cashier.
            models.UniqueConstraint(
                "register", condition=Q(status="open"), name="uniq_open_session_per_register"
            ),
            models.UniqueConstraint(
                "opened_by", condition=Q(status="open"), name="uniq_open_session_per_user"
            ),
            models.CheckConstraint(condition=Q(opening_float__gte=0), name="session_float_gte_0"),
            models.CheckConstraint(
                condition=Q(counted_cash__isnull=True) | Q(counted_cash__gte=0),
                name="session_counted_gte_0",
            ),
        ]

    def __str__(self) -> str:
        return self.number


class CashMovementKind(models.TextChoices):
    PAID_IN = "paid_in", "Paid in"
    PAID_OUT = "paid_out", "Paid out"


class CashMovement(UUIDModel):
    """Cash put into or taken out of the drawer for a reason other than a sale."""

    session = models.ForeignKey(
        RegisterSession, on_delete=models.PROTECT, related_name="cash_movements"
    )
    kind = models.CharField(max_length=10, choices=CashMovementKind.choices)
    amount = AmountField()
    reason = models.CharField(max_length=200)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name="cash_movement_amount_gt_0"),
        ]

    def __str__(self) -> str:
        return f"{self.get_kind_display()} {self.amount}"
