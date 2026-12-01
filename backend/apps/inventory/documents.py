"""Stock documents: transfers, adjustments and stocktakes.

Each state change locks the document row, checks the state machine and posts
its movements through ``services.post_movements`` in the same transaction.
Permission checks (which warehouse the user may act in) are made by the API
before these functions run; rules that hold for every caller live here.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from django.db import transaction
from django.utils import timezone

from apps.catalog.models import ProductVariant, Tracking
from apps.organizations.models import StockLocation, Warehouse
from apps.organizations.numbering import next_number

from .models import (
    AdjustmentReason,
    AdjustmentStatus,
    Bucket,
    MovementType,
    StockAdjustment,
    StockAdjustmentLine,
    StockBalance,
    Stocktake,
    StocktakeLine,
    StocktakeStatus,
    StockTransfer,
    StockTransferLine,
    TransferStatus,
)
from .services import (
    DocumentRef,
    MovementLine,
    StockError,
    clean_serials,
    default_location,
    move_between_buckets,
    post_movements,
    resolve_lot,
)

ZERO = Decimal(0)


def _locked(model: Any, pk: Any) -> Any:
    return model.objects.select_for_update().get(pk=pk)


def _require_status(doc: Any, *allowed: str) -> None:
    if doc.status not in allowed:
        raise StockError(
            f"{doc.number} is {doc.get_status_display().lower()}; this step is not allowed now.",
            "invalid_status",
        )


def _check_location(location: StockLocation | None, warehouse: Warehouse) -> StockLocation:
    if location is None:
        return default_location(warehouse)
    if location.warehouse_id != warehouse.pk:
        raise StockError(f"Location {location.code} is not in {warehouse.code}.", "wrong_location")
    return location


# --- Transfers -------------------------------------------------------------------


@dataclass
class TransferLineInput:
    variant: ProductVariant
    quantity: Decimal
    from_location: StockLocation | None = None
    lot_number: str = ""
    serials: list[str] = field(default_factory=list)


def create_transfer(
    *,
    from_warehouse: Warehouse,
    to_warehouse: Warehouse,
    lines: Sequence[TransferLineInput],
    user: Any,
    note: str = "",
) -> StockTransfer:
    if from_warehouse.pk == to_warehouse.pk:
        raise StockError("Choose two different warehouses.", "same_warehouse")
    if not lines:
        raise StockError("Add at least one item.", "no_lines")
    with transaction.atomic():
        transfer = StockTransfer.objects.create(
            organization_id=from_warehouse.organization_id,
            number=next_number(from_warehouse.organization_id, "TRF"),
            from_warehouse=from_warehouse, to_warehouse=to_warehouse,
            note=note, created_by=user,
        )  # fmt: skip
        for item in lines:
            if item.quantity <= 0:
                raise StockError("Quantities must be greater than zero.", "invalid_quantity")
            serials = clean_serials(item.serials)
            if item.variant.product.tracking == Tracking.SERIAL and len(serials) != item.quantity:
                raise StockError(
                    f"List {item.quantity:.0f} serial number(s) for {item.variant.sku}.",
                    "serials_required",
                )
            StockTransferLine.objects.create(
                transfer=transfer, variant=item.variant,
                from_location=_check_location(item.from_location, from_warehouse),
                lot=resolve_lot(item.variant, item.lot_number, create=False),
                quantity=item.quantity, serials=serials,
            )  # fmt: skip
    return transfer


def approve_transfer(transfer: StockTransfer, *, user: Any) -> StockTransfer:
    with transaction.atomic():
        transfer = _locked(StockTransfer, transfer.pk)
        _require_status(transfer, TransferStatus.DRAFT)
        transfer.status = TransferStatus.APPROVED
        transfer.approved_by = user
        transfer.approved_at = timezone.now()
        transfer.save(update_fields=["status", "approved_by", "approved_at", "updated_at"])
    return transfer


def dispatch_transfer(transfer: StockTransfer, *, user: Any) -> StockTransfer:
    """Stock leaves the source warehouse and is in transit until received."""
    with transaction.atomic():
        transfer = _locked(StockTransfer, transfer.pk)
        _require_status(transfer, TransferStatus.APPROVED)
        lines = list(transfer.lines.select_related("variant__product", "from_location__warehouse",
                                                   "lot"))  # fmt: skip
        movements = post_movements(
            [MovementLine(ln.from_location, ln.variant, -ln.quantity, MovementType.TRANSFER_OUT,
                          lot=ln.lot, serials=list(ln.serials),
                          note=f"To {transfer.to_warehouse.code}") for ln in lines],
            user=user,
            document=DocumentRef("transfer", str(transfer.pk), transfer.number),
        )  # fmt: skip
        for line, movement in zip(lines, movements, strict=True):
            line.dispatched_quantity = line.quantity
            line.unit_cost = movement.unit_cost
            line.save(update_fields=["dispatched_quantity", "unit_cost", "updated_at"])
        transfer.status = TransferStatus.DISPATCHED
        transfer.dispatched_by = user
        transfer.dispatched_at = timezone.now()
        transfer.save(update_fields=["status", "dispatched_by", "dispatched_at", "updated_at"])
    return transfer


@dataclass
class ReceiptInput:
    line_id: Any
    quantity: Decimal
    serials: list[str] = field(default_factory=list)


def receive_transfer(
    transfer: StockTransfer,
    *,
    receipts: Sequence[ReceiptInput],
    user: Any,
    location: StockLocation | None = None,
) -> StockTransfer:
    """Receive some or all of what was dispatched. Can be called several times."""
    with transaction.atomic():
        transfer = _locked(StockTransfer, transfer.pk)
        _require_status(transfer, TransferStatus.DISPATCHED, TransferStatus.PARTIALLY_RECEIVED)
        to_location = _check_location(location, transfer.to_warehouse)
        lines = {
            str(ln.pk): ln
            for ln in StockTransferLine.objects.select_for_update(of=("self",))
            .filter(transfer=transfer)
            .select_related("variant__product", "lot")
        }
        to_post: list[MovementLine] = []
        touched: list[tuple[StockTransferLine, Decimal]] = []
        for receipt in receipts:
            if receipt.quantity == 0:
                continue
            line = lines.get(str(receipt.line_id))
            if line is None:
                raise StockError("That line is not on this transfer.", "unknown_line")
            if receipt.quantity < 0 or receipt.quantity > line.in_transit:
                raise StockError(
                    f"{line.variant.sku}: receive between 0 and {line.in_transit}.",
                    "over_receipt",
                )
            serials = clean_serials(receipt.serials)
            if line.serials and not set(serials) <= set(line.serials):
                raise StockError("A serial number was not dispatched on this transfer.",
                                 "serial_not_dispatched")  # fmt: skip
            to_post.append(
                MovementLine(to_location, line.variant, receipt.quantity, MovementType.TRANSFER_IN,
                             lot=line.lot, unit_cost=line.unit_cost, serials=serials,
                             note=f"From {transfer.from_warehouse.code}")
            )  # fmt: skip
            touched.append((line, receipt.quantity))
        if not to_post:
            raise StockError("Enter a quantity to receive.", "no_lines")
        post_movements(
            to_post, user=user,
            document=DocumentRef("transfer", str(transfer.pk), transfer.number),
        )  # fmt: skip
        for line, quantity in touched:
            line.received_quantity += quantity
            line.save(update_fields=["received_quantity", "updated_at"])
        done = all(ln.received_quantity == ln.dispatched_quantity for ln in lines.values())
        transfer.status = TransferStatus.RECEIVED if done else TransferStatus.PARTIALLY_RECEIVED
        transfer.save(update_fields=["status", "updated_at"])
    return transfer


def cancel_transfer(transfer: StockTransfer, *, user: Any) -> StockTransfer:
    with transaction.atomic():
        transfer = _locked(StockTransfer, transfer.pk)
        _require_status(transfer, TransferStatus.DRAFT, TransferStatus.APPROVED)
        transfer.status = TransferStatus.CANCELLED
        transfer.save(update_fields=["status", "updated_at"])
    return transfer


# --- Adjustments -----------------------------------------------------------------


@dataclass
class AdjustmentLineInput:
    variant: ProductVariant
    quantity: Decimal  # signed for on-hand reasons; positive for damage/write-off
    location: StockLocation | None = None
    lot_number: str = ""
    unit_cost: Decimal | None = None
    serials: list[str] = field(default_factory=list)


_POSITIVE_ONLY = {AdjustmentReason.OPENING, AdjustmentReason.FOUND, AdjustmentReason.DAMAGE,
                  AdjustmentReason.WRITE_OFF}  # fmt: skip
_NEGATIVE_ONLY = {AdjustmentReason.THEFT_LOSS, AdjustmentReason.EXPIRY}


def create_adjustment(
    *,
    warehouse: Warehouse,
    reason: str,
    lines: Sequence[AdjustmentLineInput],
    user: Any,
    note: str = "",
) -> StockAdjustment:
    if not lines:
        raise StockError("Add at least one item.", "no_lines")
    with transaction.atomic():
        adjustment = StockAdjustment.objects.create(
            organization_id=warehouse.organization_id,
            number=next_number(warehouse.organization_id, "ADJ"),
            warehouse=warehouse, reason=reason, note=note, created_by=user,
        )  # fmt: skip
        for item in lines:
            if item.quantity == 0:
                raise StockError("Quantities cannot be zero.", "invalid_quantity")
            if reason in _POSITIVE_ONLY and item.quantity < 0:
                raise StockError("Enter positive quantities for this reason.", "invalid_quantity")
            if reason in _NEGATIVE_ONLY and item.quantity > 0:
                raise StockError(
                    "Enter negative quantities (stock removed) for this reason.",
                    "invalid_quantity",
                )
            if item.unit_cost is not None and (item.quantity < 0 or item.unit_cost < 0):
                raise StockError("A unit cost is only given for stock added.", "invalid_cost")
            StockAdjustmentLine.objects.create(
                adjustment=adjustment, variant=item.variant,
                location=_check_location(item.location, warehouse),
                lot_number=item.lot_number.strip(), quantity=item.quantity,
                unit_cost=item.unit_cost, serials=clean_serials(item.serials),
            )  # fmt: skip
    return adjustment


def submit_adjustment(adjustment: StockAdjustment, *, user: Any) -> StockAdjustment:
    with transaction.atomic():
        adjustment = _locked(StockAdjustment, adjustment.pk)
        _require_status(adjustment, AdjustmentStatus.DRAFT)
        adjustment.status = AdjustmentStatus.SUBMITTED
        adjustment.save(update_fields=["status", "updated_at"])
    return adjustment


def _adjustment_movements(adjustment: StockAdjustment) -> list[MovementLine]:
    out: list[MovementLine] = []
    for line in adjustment.lines.select_related("variant__product", "location__warehouse"):
        increase = line.quantity > 0 and adjustment.reason not in (
            AdjustmentReason.DAMAGE, AdjustmentReason.WRITE_OFF,
        )  # fmt: skip
        lot = resolve_lot(line.variant, line.lot_number, create=increase)
        note = adjustment.get_reason_display()
        if adjustment.reason == AdjustmentReason.DAMAGE:
            moves = move_between_buckets(
                location=line.location, variant=line.variant, quantity=line.quantity,
                from_bucket=Bucket.ON_HAND, to_bucket=Bucket.DAMAGED,
                movement_type=MovementType.DAMAGE, lot=lot, serials=list(line.serials), note=note,
            )  # fmt: skip
            moves[1].mirror_of = len(out)
            out.extend(moves)
            continue
        if adjustment.reason == AdjustmentReason.WRITE_OFF:
            out.append(MovementLine(line.location, line.variant, -line.quantity,
                                    MovementType.WRITE_OFF, Bucket.DAMAGED, lot,
                                    serials=list(line.serials), note=note))  # fmt: skip
            continue
        if adjustment.reason == AdjustmentReason.OPENING:
            kind = MovementType.OPENING
        else:
            kind = MovementType.ADJUSTMENT_IN if increase else MovementType.ADJUSTMENT_OUT
        out.append(MovementLine(line.location, line.variant, line.quantity, kind, lot=lot,
                                unit_cost=line.unit_cost, serials=list(line.serials),
                                note=note))  # fmt: skip
    return out


def decide_adjustment(adjustment: StockAdjustment, *, user: Any, approve: bool) -> StockAdjustment:
    """Approve (and post) or reject a submitted adjustment. Not by the person who raised it."""
    with transaction.atomic():
        adjustment = _locked(StockAdjustment, adjustment.pk)
        _require_status(adjustment, AdjustmentStatus.SUBMITTED)
        if adjustment.created_by_id == user.pk:
            raise StockError("Another person must approve your adjustment.", "self_approval")
        if approve:
            post_movements(
                _adjustment_movements(adjustment), user=user,
                document=DocumentRef("adjustment", str(adjustment.pk), adjustment.number),
            )  # fmt: skip
        adjustment.status = AdjustmentStatus.POSTED if approve else AdjustmentStatus.REJECTED
        adjustment.decided_by = user
        adjustment.decided_at = timezone.now()
        adjustment.save(update_fields=["status", "decided_by", "decided_at", "updated_at"])
    return adjustment


# --- Stocktakes ------------------------------------------------------------------


def start_stocktake(
    *, warehouse: Warehouse, user: Any, location: StockLocation | None = None, note: str = ""
) -> Stocktake:
    """Open a count with the current on-hand quantity of every lot-or-plain item in scope.

    Serialised items are counted by serial number through adjustments instead.
    """
    if location is not None and location.warehouse_id != warehouse.pk:
        raise StockError(f"Location {location.code} is not in {warehouse.code}.", "wrong_location")
    with transaction.atomic():
        stocktake = Stocktake.objects.create(
            organization_id=warehouse.organization_id,
            number=next_number(warehouse.organization_id, "STK"),
            warehouse=warehouse, location=location, note=note, created_by=user,
        )  # fmt: skip
        balances = StockBalance.objects.filter(warehouse=warehouse).exclude(on_hand=0)
        balances = balances.exclude(variant__product__tracking=Tracking.SERIAL)
        if location is not None:
            balances = balances.filter(location=location)
        StocktakeLine.objects.bulk_create(
            StocktakeLine(stocktake=stocktake, variant_id=b.variant_id, location_id=b.location_id,
                          lot_id=b.lot_id, expected_quantity=b.on_hand)
            for b in balances
        )  # fmt: skip
    return stocktake


def add_stocktake_line(
    stocktake: Stocktake,
    *,
    variant: ProductVariant,
    counted_quantity: Decimal,
    location: StockLocation | None = None,
    lot_number: str = "",
) -> StocktakeLine:
    """Record an item found that was not expected at this location."""
    with transaction.atomic():
        stocktake = _locked(Stocktake, stocktake.pk)
        _require_status(stocktake, StocktakeStatus.COUNTING)
        if variant.product.tracking == Tracking.SERIAL:
            raise StockError("Count serialised items with an adjustment.", "serial_not_counted")
        location = _check_location(location or stocktake.location, stocktake.warehouse)
        if stocktake.location_id and location.pk != stocktake.location_id:
            raise StockError("This count covers one location only.", "wrong_location")
        if counted_quantity < 0:
            raise StockError("Counted quantity cannot be negative.", "invalid_quantity")
        lot = resolve_lot(variant, lot_number, create=True)
        line, created = StocktakeLine.objects.get_or_create(
            stocktake=stocktake, variant=variant, location=location, lot=lot,
            defaults={"expected_quantity": ZERO, "counted_quantity": counted_quantity},
        )  # fmt: skip
        if not created:
            line.counted_quantity = counted_quantity
            line.save(update_fields=["counted_quantity", "updated_at"])
    return line


def record_counts(stocktake: Stocktake, counts: dict[str, Decimal | None]) -> None:
    with transaction.atomic():
        stocktake = _locked(Stocktake, stocktake.pk)
        _require_status(stocktake, StocktakeStatus.COUNTING)
        lines = {str(ln.pk): ln for ln in stocktake.lines.select_for_update()}
        for line_id, counted in counts.items():
            line = lines.get(str(line_id))
            if line is None:
                raise StockError("That line is not on this count.", "unknown_line")
            if counted is not None and counted < 0:
                raise StockError("Counted quantity cannot be negative.", "invalid_quantity")
            line.counted_quantity = counted
            line.save(update_fields=["counted_quantity", "updated_at"])


def post_stocktake(stocktake: Stocktake, *, user: Any) -> Stocktake:
    """Post ``counted − expected`` for every counted line as a gain or loss.

    Movements between starting the count and posting it are kept: only the
    difference the count found is applied.
    """
    with transaction.atomic():
        stocktake = _locked(Stocktake, stocktake.pk)
        _require_status(stocktake, StocktakeStatus.COUNTING)
        lines = list(stocktake.lines.select_related("variant__product", "location__warehouse",
                                                    "lot"))  # fmt: skip
        if any(ln.counted_quantity is None for ln in lines):
            raise StockError("Every line needs a count before posting (enter 0 if none).",
                             "uncounted_lines")  # fmt: skip
        to_post = []
        for line in lines:
            assert line.counted_quantity is not None
            variance = line.counted_quantity - line.expected_quantity
            line.posted_variance = variance
            line.save(update_fields=["posted_variance", "updated_at"])
            if variance:
                kind = MovementType.STOCKTAKE_GAIN if variance > 0 else MovementType.STOCKTAKE_LOSS
                to_post.append(MovementLine(line.location, line.variant, variance, kind,
                                            lot=line.lot, note=stocktake.number))  # fmt: skip
        if to_post:
            post_movements(
                to_post, user=user,
                document=DocumentRef("stocktake", str(stocktake.pk), stocktake.number),
            )  # fmt: skip
        stocktake.status = StocktakeStatus.POSTED
        stocktake.posted_by = user
        stocktake.posted_at = timezone.now()
        stocktake.save(update_fields=["status", "posted_by", "posted_at", "updated_at"])
    return stocktake


def cancel_stocktake(stocktake: Stocktake, *, user: Any) -> Stocktake:
    with transaction.atomic():
        stocktake = _locked(Stocktake, stocktake.pk)
        _require_status(stocktake, StocktakeStatus.COUNTING)
        stocktake.status = StocktakeStatus.CANCELLED
        stocktake.save(update_fields=["status", "updated_at"])
    return stocktake
