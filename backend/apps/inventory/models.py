"""Inventory: a ledger of immutable movements, with balances kept in step.

Every stock change is a ``StockMovement`` posted by ``apps.inventory.services``.
``StockBalance`` rows are a running total of those movements per location,
variant and lot, locked with ``SELECT … FOR UPDATE`` while they change. Balances
can always be rebuilt from movements (``services.reconcile``). See ADR-0007.

Quantities are in the product's base unit.

Buckets:

- ``on_hand``: physically present and sellable once not reserved.
- ``reserved``: part of ``on_hand`` promised to an order. ``available = on_hand - reserved``.
- ``quarantine``: present but held (inspection, dispute). Not part of ``on_hand``.
- ``damaged``: present but unsellable. Not part of ``on_hand``.

Incoming (open purchase orders) and in-transit (dispatched transfers) are
derived from their documents.
"""

from typing import Any

from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Upper

from apps.catalog.models import ProductVariant
from apps.core.decimals import PriceField, QuantityField
from apps.core.models import UUIDModel
from apps.organizations.models import Organization, StockLocation, Warehouse


class Bucket(models.TextChoices):
    ON_HAND = "on_hand", "On hand"
    RESERVED = "reserved", "Reserved"
    QUARANTINE = "quarantine", "Quarantine"
    DAMAGED = "damaged", "Damaged"


# Buckets that hold physical, valued stock. ``reserved`` is a claim on on_hand.
VALUED_BUCKETS = (Bucket.ON_HAND, Bucket.QUARANTINE, Bucket.DAMAGED)


class MovementType(models.TextChoices):
    OPENING = "opening", "Opening stock"
    PURCHASE_RECEIPT = "purchase_receipt", "Purchase receipt"
    SUPPLIER_RETURN = "supplier_return", "Supplier return"
    TRANSFER_OUT = "transfer_out", "Transfer out"
    TRANSFER_IN = "transfer_in", "Transfer in"
    ADJUSTMENT_IN = "adjustment_in", "Adjustment in"
    ADJUSTMENT_OUT = "adjustment_out", "Adjustment out"
    STOCKTAKE_GAIN = "stocktake_gain", "Stocktake gain"
    STOCKTAKE_LOSS = "stocktake_loss", "Stocktake loss"
    DAMAGE = "damage", "Moved to damaged"
    QUARANTINE = "quarantine", "Moved to quarantine"
    RELEASE = "release", "Released from quarantine"
    WRITE_OFF = "write_off", "Damaged stock written off"
    RESERVE = "reserve", "Reserved"
    UNRESERVE = "unreserve", "Reservation released"
    SALES_ISSUE = "sales_issue", "Sales issue"
    CUSTOMER_RETURN = "customer_return", "Customer return"
    REVERSAL = "reversal", "Reversal"


class Lot(UUIDModel):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    variant = models.ForeignKey(ProductVariant, on_delete=models.PROTECT, related_name="lots")
    lot_number = models.CharField(max_length=60)
    expiry_date = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["expiry_date", "lot_number"]
        constraints = [
            models.UniqueConstraint("variant", Upper("lot_number"), name="uniq_lot_per_variant"),
        ]

    def __str__(self) -> str:
        return self.lot_number


class SerialStatus(models.TextChoices):
    IN_STOCK = "in_stock", "In stock"
    IN_TRANSIT = "in_transit", "In transit"
    ISSUED = "issued", "Issued"
    RETURNED = "returned", "Returned to supplier"
    WRITTEN_OFF = "written_off", "Written off"


class SerialNumber(UUIDModel):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    variant = models.ForeignKey(ProductVariant, on_delete=models.PROTECT, related_name="serials")
    serial = models.CharField(max_length=80)
    status = models.CharField(max_length=12, choices=SerialStatus.choices)
    location = models.ForeignKey(
        StockLocation, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )

    class Meta:
        ordering = ["serial"]
        constraints = [
            models.UniqueConstraint("variant", Upper("serial"), name="uniq_serial_per_variant"),
            models.CheckConstraint(
                condition=Q(status="in_stock", location__isnull=False) | ~Q(status="in_stock"),
                name="serial_in_stock_has_location",
            ),
        ]

    def __str__(self) -> str:
        return self.serial


class StockBalance(models.Model):
    """Running totals per location, variant and lot. Changed only by the posting service."""

    id = models.BigAutoField(primary_key=True)
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="+")
    location = models.ForeignKey(StockLocation, on_delete=models.PROTECT, related_name="+")
    variant = models.ForeignKey(ProductVariant, on_delete=models.PROTECT, related_name="+")
    lot = models.ForeignKey(Lot, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    on_hand = QuantityField(default=0)
    reserved = QuantityField(default=0)
    quarantine = QuantityField(default=0)
    damaged = QuantityField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                "location",
                "variant",
                "lot",
                name="uniq_balance_key",
                nulls_distinct=False,
            ),  # fmt: skip
            # Negative stock is blocked by the database, whatever the code does.
            models.CheckConstraint(condition=Q(on_hand__gte=0), name="balance_on_hand_gte_0"),
            models.CheckConstraint(condition=Q(reserved__gte=0), name="balance_reserved_gte_0"),
            models.CheckConstraint(
                condition=Q(reserved__lte=F("on_hand")), name="balance_reserved_lte_on_hand"
            ),
            models.CheckConstraint(condition=Q(quarantine__gte=0), name="balance_quarantine_gte_0"),
            models.CheckConstraint(condition=Q(damaged__gte=0), name="balance_damaged_gte_0"),
        ]
        indexes = [models.Index(fields=["warehouse", "variant"])]

    def __str__(self) -> str:
        return f"{self.location_id}/{self.variant_id}: {self.on_hand}"

    @property
    def available(self) -> Any:
        return self.on_hand - self.reserved


class StockMovementQuerySet(models.QuerySet["StockMovement"]):
    def update(self, **kwargs: object) -> int:
        raise PermissionError("Posted stock movements are immutable. Post a reversal instead.")

    def delete(self) -> tuple[int, dict[str, int]]:
        raise PermissionError("Posted stock movements are immutable. Post a reversal instead.")


class StockMovement(models.Model):
    """One posted change to one bucket of one balance. Never updated or deleted."""

    # A database sequence, so ``id`` is also the posting order.
    id = models.BigAutoField(primary_key=True)
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="+")
    location = models.ForeignKey(StockLocation, on_delete=models.PROTECT, related_name="+")
    variant = models.ForeignKey(ProductVariant, on_delete=models.PROTECT, related_name="+")
    lot = models.ForeignKey(Lot, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    movement_type = models.CharField(max_length=20, choices=MovementType.choices)
    bucket = models.CharField(max_length=10, choices=Bucket.choices)
    quantity = QuantityField()  # signed, base units
    # Cost per base unit and the signed value change. Zero for reservations.
    unit_cost = PriceField(default=0)
    value = models.DecimalField(max_digits=20, decimal_places=4, default=0)
    bucket_balance_after = QuantityField()
    document_type = models.CharField(max_length=30, blank=True)
    document_id = models.CharField(max_length=64, blank=True)
    document_number = models.CharField(max_length=30, blank=True)
    reversal_of = models.ForeignKey(
        "self", on_delete=models.PROTECT, null=True, blank=True, related_name="reversals"
    )
    serials = models.JSONField(default=list, blank=True)
    note = models.CharField(max_length=255, blank=True)
    posted_at = models.DateTimeField(auto_now_add=True, db_index=True)
    posted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="+"
    )
    request_id = models.CharField(max_length=64, blank=True)

    objects = StockMovementQuerySet.as_manager()

    class Meta:
        ordering = ["-id"]
        constraints = [
            models.CheckConstraint(condition=~Q(quantity=0), name="movement_quantity_not_zero"),
            # A movement is reversed at most once.
            models.UniqueConstraint("reversal_of", name="uniq_movement_reversal"),
        ]
        indexes = [
            models.Index(fields=["organization", "variant", "id"]),
            models.Index(fields=["warehouse", "id"]),
            models.Index(fields=["document_type", "document_id"]),
        ]

    def __str__(self) -> str:
        return f"#{self.pk} {self.movement_type} {self.quantity}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            raise PermissionError("Posted stock movements are immutable. Post a reversal instead.")
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> Any:
        raise PermissionError("Posted stock movements are immutable. Post a reversal instead.")


class VariantCost(models.Model):
    """Weighted average cost of a variant across the organization (ADR-0007).

    ``quantity`` and ``value`` are the sums of valued movements, so they can be
    recomputed from the ledger at any time.
    """

    variant = models.OneToOneField(
        ProductVariant, on_delete=models.PROTECT, primary_key=True, related_name="cost"
    )
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    quantity = QuantityField(default=0)
    value = models.DecimalField(max_digits=20, decimal_places=4, default=0)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"{self.variant_id}: {self.quantity} @ {self.value}"

    @property
    def average_cost(self) -> Any:
        from apps.core.decimals import q_price

        return q_price(self.value / self.quantity) if self.quantity else None


class ReservationStatus(models.TextChoices):
    ACTIVE = "active", "Active"
    RELEASED = "released", "Released"
    CONSUMED = "consumed", "Consumed"


class StockReservation(UUIDModel):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="+")
    location = models.ForeignKey(StockLocation, on_delete=models.PROTECT, related_name="+")
    variant = models.ForeignKey(ProductVariant, on_delete=models.PROTECT, related_name="+")
    lot = models.ForeignKey(Lot, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    quantity = QuantityField()
    status = models.CharField(
        max_length=10, choices=ReservationStatus.choices, default=ReservationStatus.ACTIVE
    )
    reference = models.CharField(max_length=60, help_text="What the stock is held for")
    note = models.CharField(max_length=255, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="+"
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name="reservation_qty_positive"),
        ]


class ReorderRule(UUIDModel):
    """Low-stock threshold for a variant in a warehouse, in base units."""

    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="+")
    variant = models.ForeignKey(ProductVariant, on_delete=models.CASCADE, related_name="+")
    min_quantity = QuantityField()
    reorder_quantity = QuantityField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint("warehouse", "variant", name="uniq_reorder_rule"),
            models.CheckConstraint(condition=Q(min_quantity__gte=0), name="reorder_min_gte_0"),
        ]


# --- Documents -------------------------------------------------------------------


class TransferStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    APPROVED = "approved", "Approved"
    DISPATCHED = "dispatched", "Dispatched"
    PARTIALLY_RECEIVED = "partially_received", "Partially received"
    RECEIVED = "received", "Received"
    CANCELLED = "cancelled", "Cancelled"


class StockTransfer(UUIDModel):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    number = models.CharField(max_length=30)
    from_warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="+")
    to_warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="+")
    status = models.CharField(
        max_length=20, choices=TransferStatus.choices, default=TransferStatus.DRAFT
    )
    note = models.CharField(max_length=255, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="+"
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    dispatched_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    dispatched_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint("organization", "number", name="uniq_transfer_number"),
            models.CheckConstraint(
                condition=~Q(from_warehouse=F("to_warehouse")), name="transfer_different_sites"
            ),
        ]


class StockTransferLine(UUIDModel):
    transfer = models.ForeignKey(StockTransfer, on_delete=models.CASCADE, related_name="lines")
    variant = models.ForeignKey(ProductVariant, on_delete=models.PROTECT, related_name="+")
    from_location = models.ForeignKey(StockLocation, on_delete=models.PROTECT, related_name="+")
    lot = models.ForeignKey(Lot, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    quantity = QuantityField()
    serials = models.JSONField(default=list, blank=True)
    dispatched_quantity = QuantityField(default=0)
    received_quantity = QuantityField(default=0)
    # Cost per base unit when dispatched; receipts bring stock back at this cost.
    unit_cost = PriceField(default=0)

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name="transfer_line_qty_positive"),
            models.CheckConstraint(
                condition=Q(received_quantity__lte=F("dispatched_quantity")),
                name="transfer_line_received_lte_dispatched",
            ),
        ]

    @property
    def in_transit(self) -> Any:
        return self.dispatched_quantity - self.received_quantity


class AdjustmentReason(models.TextChoices):
    OPENING = "opening", "Opening stock"
    COUNT_CORRECTION = "count_correction", "Count correction"
    FOUND = "found", "Found stock"
    DAMAGE = "damage", "Damaged (move to damaged)"
    WRITE_OFF = "write_off", "Write off damaged stock"
    THEFT_LOSS = "theft_loss", "Theft or loss"
    EXPIRY = "expiry", "Expired"
    OTHER = "other", "Other"


class AdjustmentStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    SUBMITTED = "submitted", "Waiting for approval"
    POSTED = "posted", "Approved and posted"
    REJECTED = "rejected", "Rejected"


class StockAdjustment(UUIDModel):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    number = models.CharField(max_length=30)
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="+")
    reason = models.CharField(max_length=20, choices=AdjustmentReason.choices)
    status = models.CharField(
        max_length=10, choices=AdjustmentStatus.choices, default=AdjustmentStatus.DRAFT
    )
    note = models.CharField(max_length=255, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="+"
    )
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint("organization", "number", name="uniq_adjustment_number"),
        ]


class StockAdjustmentLine(UUIDModel):
    adjustment = models.ForeignKey(StockAdjustment, on_delete=models.CASCADE, related_name="lines")
    variant = models.ForeignKey(ProductVariant, on_delete=models.PROTECT, related_name="+")
    location = models.ForeignKey(StockLocation, on_delete=models.PROTECT, related_name="+")
    lot_number = models.CharField(max_length=60, blank=True)
    quantity = QuantityField()  # signed, base units
    # For increases only; empty means the current average cost.
    unit_cost = PriceField(null=True, blank=True)
    serials = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.CheckConstraint(condition=~Q(quantity=0), name="adjustment_line_not_zero"),
        ]


class StocktakeStatus(models.TextChoices):
    COUNTING = "counting", "Counting"
    POSTED = "posted", "Posted"
    CANCELLED = "cancelled", "Cancelled"


class Stocktake(UUIDModel):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    number = models.CharField(max_length=30)
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="+")
    location = models.ForeignKey(
        StockLocation, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    status = models.CharField(
        max_length=10, choices=StocktakeStatus.choices, default=StocktakeStatus.COUNTING
    )
    note = models.CharField(max_length=255, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="+"
    )
    posted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    posted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint("organization", "number", name="uniq_stocktake_number"),
        ]


class StocktakeLine(UUIDModel):
    stocktake = models.ForeignKey(Stocktake, on_delete=models.CASCADE, related_name="lines")
    variant = models.ForeignKey(ProductVariant, on_delete=models.PROTECT, related_name="+")
    location = models.ForeignKey(StockLocation, on_delete=models.PROTECT, related_name="+")
    lot = models.ForeignKey(Lot, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    # On hand when counting started; variance is posted against on hand at posting.
    expected_quantity = QuantityField(default=0)
    counted_quantity = QuantityField(null=True, blank=True)
    posted_variance = QuantityField(null=True, blank=True)

    class Meta:
        ordering = ["location__code", "variant__sku"]
        constraints = [
            models.UniqueConstraint(
                "stocktake",
                "location",
                "variant",
                "lot",
                name="uniq_stocktake_line",
                nulls_distinct=False,
            ),  # fmt: skip
        ]
