"""Fulfilment and delivery (Phase 6): delivery zones and their charges, drivers,
vehicles, pick lists, deliveries and proof of delivery. See ADR-0010.

Quantities on pick lists and deliveries are in the item's base unit, like the stock
ledger. Stock stays reserved for the order until it is delivered; confirming a
delivery consumes the reservations and posts the sales issue.
"""

from __future__ import annotations

import os

from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Upper

from apps.core.decimals import AmountField, QuantityField
from apps.core.models import UUIDModel
from apps.inventory.models import Lot, StockLocation, StockReservation
from apps.organizations.models import Branch, Organization, Warehouse
from apps.shop.models import OnlineOrder, OnlineOrderLine


class PrivateStorage(FileSystemStorage):
    """Files under ``PRIVATE_MEDIA_ROOT``, read from settings on every use. No URL:
    an API view that checks permissions streams them."""

    @property
    def base_location(self) -> str:
        return str(settings.PRIVATE_MEDIA_ROOT)

    @property
    def location(self) -> str:
        return os.path.abspath(self.base_location)

    def url(self, name: str | None) -> str:
        raise ValueError("Private files have no public URL.")


def private_storage() -> FileSystemStorage:
    """Proof-of-delivery files are never served from a public URL."""
    return PrivateStorage()


class DeliveryZone(UUIDModel):
    """An area the store delivers to, with its charge rules."""

    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    code = models.CharField(max_length=20)
    name = models.CharField(max_length=100)
    name_ar = models.CharField(max_length=100, blank=True)
    areas = models.CharField(max_length=300, blank=True, help_text="Areas covered, for customers")
    areas_ar = models.CharField(max_length=300, blank=True)
    base_fee = AmountField(default=0)
    free_over = AmountField(null=True, blank=True, help_text="Free delivery from this subtotal")
    heavy_over_kg = models.DecimalField(
        max_digits=12, decimal_places=3, null=True, blank=True,
        help_text="Orders heavier than this pay the heavy-load fee",
    )  # fmt: skip
    heavy_fee = AmountField(default=0)
    sort_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["sort_order", "name"]
        constraints = [
            models.UniqueConstraint("organization", Upper("code"), name="uniq_delivery_zone_code"),
            models.CheckConstraint(
                condition=Q(base_fee__gte=0, heavy_fee__gte=0), name="zone_fees_gte_0"
            ),
            models.CheckConstraint(
                condition=Q(free_over__isnull=True) | Q(free_over__gte=0),
                name="zone_free_over_gte_0",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.code} {self.name}"


class Driver(UUIDModel):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="drivers")
    # The staff login the driver uses to see and complete their deliveries.
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
        related_name="driver",
    )  # fmt: skip
    name = models.CharField(max_length=100)
    phone = models.CharField(max_length=30)
    licence_number = models.CharField(max_length=40, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class VehicleKind(models.TextChoices):
    VAN = "van", "Van"
    PICKUP = "pickup", "Pickup truck"
    TRUCK = "truck", "Truck"
    FLATBED = "flatbed", "Flatbed lorry"


class Vehicle(UUIDModel):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="vehicles")
    plate_number = models.CharField(max_length=20)
    kind = models.CharField(max_length=10, choices=VehicleKind.choices, default=VehicleKind.VAN)
    capacity_kg = models.DecimalField(max_digits=12, decimal_places=3)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["plate_number"]
        constraints = [
            models.UniqueConstraint(
                "organization", Upper("plate_number"), name="uniq_vehicle_plate"
            ),
            models.CheckConstraint(condition=Q(capacity_kg__gt=0), name="vehicle_capacity_gt_0"),
        ]

    def __str__(self) -> str:
        return self.plate_number


class PickListStatus(models.TextChoices):
    OPEN = "open", "To pick"
    PICKED = "picked", "Picked"
    CANCELLED = "cancelled", "Cancelled"


class PickList(UUIDModel):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    number = models.CharField(max_length=40)
    order = models.ForeignKey(OnlineOrder, on_delete=models.PROTECT, related_name="pick_lists")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="+")
    status = models.CharField(
        max_length=10, choices=PickListStatus.choices, default=PickListStatus.OPEN
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="+"
    )
    picked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
        related_name="+",
    )  # fmt: skip
    picked_at = models.DateTimeField(null=True, blank=True)
    note = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint("organization", "number", name="uniq_pick_list_number"),
            # One pick list at a time per order, so two pickers never pick the same items.
            models.UniqueConstraint(
                "order", condition=Q(status="open"), name="uniq_open_pick_list_per_order"
            ),
        ]

    def __str__(self) -> str:
        return self.number


class PickListLine(UUIDModel):
    pick_list = models.ForeignKey(PickList, on_delete=models.CASCADE, related_name="lines")
    order_line = models.ForeignKey(OnlineOrderLine, on_delete=models.PROTECT, related_name="+")
    reservation = models.ForeignKey(StockReservation, on_delete=models.PROTECT, related_name="+")
    location = models.ForeignKey(StockLocation, on_delete=models.PROTECT, related_name="+")
    lot = models.ForeignKey(Lot, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    quantity = QuantityField(help_text="To pick, in base units")
    picked_quantity = QuantityField(default=0)

    class Meta:
        ordering = ["location__code", "id"]
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name="pick_line_qty_gt_0"),
            models.CheckConstraint(
                condition=Q(picked_quantity__gte=0, picked_quantity__lte=F("quantity")),
                name="pick_line_picked_lte_qty",
            ),
        ]


class DeliverySlot(models.TextChoices):
    MORNING = "morning", "Morning (8:00 to 12:00)"
    AFTERNOON = "afternoon", "Afternoon (12:00 to 16:00)"
    EVENING = "evening", "Evening (16:00 to 20:00)"


class DeliveryStatus(models.TextChoices):
    PLANNED = "planned", "Planned"
    SCHEDULED = "scheduled", "Scheduled"
    OUT_FOR_DELIVERY = "out_for_delivery", "Out for delivery"
    DELIVERED = "delivered", "Delivered"
    FAILED = "failed", "Delivery failed"
    CANCELLED = "cancelled", "Cancelled"


#: Deliveries whose lines still count against what is picked and waiting.
OPEN_DELIVERY_STATUSES = [
    DeliveryStatus.PLANNED,
    DeliveryStatus.SCHEDULED,
    DeliveryStatus.OUT_FOR_DELIVERY,
    DeliveryStatus.FAILED,
]


class FailureReason(models.TextChoices):
    NOBODY_AT_SITE = "nobody_at_site", "Nobody at the site"
    WRONG_ADDRESS = "wrong_address", "Address not found"
    ACCESS = "access", "Site not accessible"
    REFUSED = "refused", "Customer refused the goods"
    DAMAGED = "damaged", "Goods damaged on the way"
    VEHICLE = "vehicle", "Vehicle problem"
    OTHER = "other", "Other"


class Delivery(UUIDModel):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    number = models.CharField(max_length=40)
    order = models.ForeignKey(OnlineOrder, on_delete=models.PROTECT, related_name="deliveries")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="+")
    zone = models.ForeignKey(
        DeliveryZone, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    status = models.CharField(
        max_length=20, choices=DeliveryStatus.choices, default=DeliveryStatus.PLANNED
    )
    scheduled_date = models.DateField(null=True, blank=True)
    slot = models.CharField(max_length=10, choices=DeliverySlot.choices, blank=True)
    driver = models.ForeignKey(
        Driver, on_delete=models.PROTECT, null=True, blank=True, related_name="deliveries"
    )
    vehicle = models.ForeignKey(
        Vehicle, on_delete=models.PROTECT, null=True, blank=True, related_name="deliveries"
    )
    weight_kg = models.DecimalField(max_digits=12, decimal_places=3, default=0)
    attempts = models.PositiveSmallIntegerField(default=0, help_text="Times sent out")
    dispatched_at = models.DateTimeField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    failure_reason = models.CharField(max_length=20, choices=FailureReason.choices, blank=True)
    failure_note = models.CharField(max_length=300, blank=True)
    cancel_reason = models.CharField(max_length=200, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="+"
    )

    class Meta:
        ordering = ["-created_at"]
        verbose_name_plural = "deliveries"
        constraints = [
            models.UniqueConstraint("organization", "number", name="uniq_delivery_number"),
            models.CheckConstraint(
                condition=~Q(status__in=["scheduled", "out_for_delivery", "delivered"])
                | Q(scheduled_date__isnull=False, driver__isnull=False, vehicle__isnull=False),
                name="delivery_scheduled_has_crew",
            ),
            models.CheckConstraint(
                condition=~Q(status="delivered") | Q(delivered_at__isnull=False),
                name="delivery_delivered_has_time",
            ),
            models.CheckConstraint(
                condition=~Q(status="failed") | ~Q(failure_reason=""),
                name="delivery_failed_has_reason",
            ),
        ]
        indexes = [models.Index(fields=["scheduled_date", "status"])]

    def __str__(self) -> str:
        return self.number


class DeliveryLine(UUIDModel):
    delivery = models.ForeignKey(Delivery, on_delete=models.CASCADE, related_name="lines")
    order_line = models.ForeignKey(OnlineOrderLine, on_delete=models.PROTECT, related_name="+")
    quantity = QuantityField(help_text="Sent, in base units")
    delivered_quantity = QuantityField(default=0)

    class Meta:
        ordering = ["order_line__line_no"]
        constraints = [
            models.UniqueConstraint("delivery", "order_line", name="uniq_delivery_order_line"),
            models.CheckConstraint(condition=Q(quantity__gt=0), name="delivery_line_qty_gt_0"),
            models.CheckConstraint(
                condition=Q(delivered_quantity__gte=0, delivered_quantity__lte=F("quantity")),
                name="delivery_line_delivered_lte_qty",
            ),
        ]


class DeliveryEvent(models.Model):
    """What happened to a delivery, in order. Never changed or deleted."""

    id = models.BigAutoField(primary_key=True)
    delivery = models.ForeignKey(Delivery, on_delete=models.CASCADE, related_name="events")
    status = models.CharField(max_length=20, choices=DeliveryStatus.choices)
    note = models.CharField(max_length=300, blank=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="+"
    )
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["at", "id"]

    def __str__(self) -> str:
        return f"{self.delivery_id} {self.status}"


class ProofOfDelivery(UUIDModel):
    delivery = models.OneToOneField(Delivery, on_delete=models.PROTECT, related_name="proof")
    recipient_name = models.CharField(max_length=100)
    note = models.CharField(max_length=300, blank=True)
    signature = models.FileField(storage=private_storage, upload_to="pod/%Y/%m/", blank=True)
    photo = models.FileField(storage=private_storage, upload_to="pod/%Y/%m/", blank=True)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="+"
    )

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=~Q(signature="") | ~Q(photo=""), name="proof_has_signature_or_photo"
            ),
        ]
