"""Stock posting. The only code that writes ``StockMovement`` and ``StockBalance`` rows.

``post_movements`` runs in one transaction and:

1. validates every line (stocked product, lot/serial rules, 4-decimal quantities);
2. locks the affected balance rows, then the affected cost rows, each in primary
   key order, so two postings never deadlock and never both spend the same stock;
3. checks each bucket has enough stock (the database check constraints are the
   backstop), values the line at weighted average cost (ADR-0007) and writes
   the movement, the new balance and the new average.

Callers own the surrounding document (transfer, receipt, adjustment…) and its
permission checks.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from django.db import IntegrityError, transaction
from django.db.models import Q, Sum
from rest_framework import status
from rest_framework.exceptions import APIException

from apps.catalog.models import ProductType, ProductVariant, Tracking
from apps.core.decimals import q_price, q_quantity
from apps.core.request_context import get_request_id
from apps.organizations.models import StockLocation, Warehouse

from .models import (
    VALUED_BUCKETS,
    Bucket,
    Lot,
    MovementType,
    ReservationStatus,
    SerialNumber,
    SerialStatus,
    StockBalance,
    StockMovement,
    StockReservation,
    VariantCost,
)

ZERO = Decimal(0)
VALUE_PLACES = Decimal("0.0001")


def q_value(value: Decimal) -> Decimal:
    return q_price(value)  # values keep 4 places like costs; totals round to 2 places


class StockError(APIException):
    """A posting that the ledger refuses. Answers 400 with a specific code."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "stock_error"
    default_detail = "This stock change is not allowed."

    def __init__(self, detail: str, code: str | None = None) -> None:
        super().__init__(detail, code or self.default_code)


class InsufficientStock(StockError):
    """Not enough stock in the bucket. Answers 409 so clients can retry with less."""

    status_code = status.HTTP_409_CONFLICT  # type: ignore[assignment]
    default_code = "insufficient_stock"


@dataclass
class MovementLine:
    location: StockLocation
    variant: ProductVariant
    quantity: Decimal  # signed, base units
    movement_type: str
    bucket: str = Bucket.ON_HAND
    lot: Lot | None = None
    # Increases: cost per base unit (``None`` = current average) or the exact value.
    unit_cost: Decimal | None = None
    value: Decimal | None = None
    # Use the opposite of an earlier line's value (bucket-to-bucket moves keep value).
    mirror_of: int | None = None
    serials: list[str] = field(default_factory=list)
    note: str = ""
    reversal_of: StockMovement | None = None


@dataclass(frozen=True)
class DocumentRef:
    type: str = ""
    id: str = ""
    number: str = ""


# Serial status after an outgoing movement of each type.
_SERIAL_OUT_STATUS = {
    MovementType.TRANSFER_OUT: SerialStatus.IN_TRANSIT,
    MovementType.SUPPLIER_RETURN: SerialStatus.RETURNED,
    MovementType.SALES_ISSUE: SerialStatus.ISSUED,
    MovementType.ADJUSTMENT_OUT: SerialStatus.WRITTEN_OFF,
    MovementType.STOCKTAKE_LOSS: SerialStatus.WRITTEN_OFF,
    MovementType.WRITE_OFF: SerialStatus.WRITTEN_OFF,
}
# Types that bring a serial number (back) into stock.
_SERIAL_IN_TYPES = {
    MovementType.OPENING,
    MovementType.PURCHASE_RECEIPT,
    MovementType.TRANSFER_IN,
    MovementType.ADJUSTMENT_IN,
    MovementType.STOCKTAKE_GAIN,
    MovementType.CUSTOMER_RETURN,
}


# --- Locations ---------------------------------------------------------------------


def default_location(warehouse: Warehouse) -> StockLocation:
    """The warehouse's ``MAIN`` location, created the first time it is needed."""
    location = StockLocation.objects.filter(warehouse=warehouse, code__iexact="MAIN").first()
    if location is not None:
        return location
    try:
        with transaction.atomic():
            return StockLocation.objects.create(warehouse=warehouse, code="MAIN", name="Main")
    except IntegrityError:
        return StockLocation.objects.get(warehouse=warehouse, code__iexact="MAIN")


def resolve_lot(variant: ProductVariant, lot_number: str, *, create: bool) -> Lot | None:
    """The variant's lot with this number. ``create`` adds it for incoming stock."""
    lot_number = (lot_number or "").strip()
    tracking = variant.product.tracking
    if tracking != Tracking.LOT:
        if lot_number:
            raise StockError(f"{variant.sku} is not tracked by lot.", "lot_not_tracked")
        return None
    if not lot_number:
        raise StockError(f"Enter a lot number for {variant.sku}.", "lot_required")
    lot = Lot.objects.filter(variant=variant, lot_number__iexact=lot_number).first()
    if lot is None:
        if not create:
            raise StockError(f"{variant.sku} has no lot {lot_number}.", "lot_not_found")
        try:
            with transaction.atomic():
                lot = Lot.objects.create(
                    organization_id=variant.organization_id, variant=variant, lot_number=lot_number
                )
        except IntegrityError:
            lot = Lot.objects.get(variant=variant, lot_number__iexact=lot_number)
    return lot


def clean_serials(raw: Iterable[Any]) -> list[str]:
    serials = [str(s).strip().upper() for s in raw if str(s).strip()]
    if len(set(serials)) != len(serials):
        raise StockError("A serial number is listed twice.", "serial_duplicate")
    return serials


# --- Posting -----------------------------------------------------------------------


def _validate(line: MovementLine) -> None:
    variant = line.variant
    product = variant.product
    if product.product_type != ProductType.STOCKED:
        raise StockError(f"{variant.sku} is not a stocked item.", "not_stocked")
    if line.location.warehouse.organization_id != variant.organization_id:
        raise StockError("Location and item belong to different organizations.")
    if q_quantity(line.quantity) != line.quantity or line.quantity == 0:
        raise StockError(
            f"Quantity for {variant.sku} must be non-zero with at most 4 decimal places.",
            "invalid_quantity",
        )
    if product.tracking == Tracking.LOT and line.lot is None:
        raise StockError(f"Enter a lot number for {variant.sku}.", "lot_required")
    if product.tracking != Tracking.LOT and line.lot is not None:
        raise StockError(f"{variant.sku} is not tracked by lot.", "lot_not_tracked")
    if line.lot is not None and line.lot.variant_id != variant.pk:
        raise StockError("The lot belongs to another item.")
    if product.tracking == Tracking.SERIAL:
        if line.quantity != line.quantity.to_integral_value():
            raise StockError(f"{variant.sku} is serialised; use whole numbers.", "invalid_quantity")
        if line.bucket != Bucket.RESERVED and len(line.serials) != abs(line.quantity):
            raise StockError(
                f"List {abs(line.quantity):.0f} serial number(s) for {variant.sku}.",
                "serials_required",
            )
    elif line.serials:
        raise StockError(f"{variant.sku} is not tracked by serial number.", "serial_not_tracked")


def _lock_balances(lines: Sequence[MovementLine]) -> dict[tuple[Any, Any, Any], StockBalance]:
    keys = sorted(
        {(ln.location.pk, ln.variant.pk, ln.lot.pk if ln.lot else None) for ln in lines},
        key=lambda k: (str(k[0]), str(k[1]), str(k[2])),
    )
    by_key = {(ln.location.pk, ln.variant.pk, ln.lot.pk if ln.lot else None): ln for ln in lines}
    ids = []
    for key in keys:
        line = by_key[key]
        lookup = {"location_id": key[0], "variant_id": key[1], "lot_id": key[2]}
        balance_id = StockBalance.objects.filter(**lookup).values_list("id", flat=True).first()
        if balance_id is None:
            try:
                with transaction.atomic():
                    balance_id = StockBalance.objects.create(
                        organization_id=line.variant.organization_id,
                        warehouse_id=line.location.warehouse_id,
                        **lookup,
                    ).pk
            except IntegrityError:  # created concurrently
                balance_id = StockBalance.objects.values_list("id", flat=True).get(**lookup)
        ids.append(balance_id)
    locked = StockBalance.objects.select_for_update().filter(id__in=ids).order_by("id")
    return {(b.location_id, b.variant_id, b.lot_id): b for b in locked}


def _lock_costs(lines: Sequence[MovementLine]) -> dict[Any, VariantCost]:
    variants = {ln.variant.pk: ln.variant for ln in lines if ln.bucket in VALUED_BUCKETS}
    for variant in variants.values():
        if not VariantCost.objects.filter(variant=variant).exists():
            try:
                with transaction.atomic():
                    VariantCost.objects.create(
                        variant=variant, organization_id=variant.organization_id
                    )
            except IntegrityError:
                pass
    locked = (
        VariantCost.objects.select_for_update()
        .filter(variant_id__in=variants)
        .order_by("variant_id")
    )
    return {c.variant_id: c for c in locked}


def _apply_serials(line: MovementLine) -> None:
    if not line.serials or line.bucket == Bucket.RESERVED:
        return
    variant = line.variant
    existing = {
        s.serial.upper(): s
        for s in SerialNumber.objects.select_for_update().filter(
            variant=variant, serial__in=line.serials
        )
    }
    if line.quantity > 0 and line.movement_type in _SERIAL_IN_TYPES:
        for serial in line.serials:
            record = existing.get(serial)
            if record is None:
                SerialNumber.objects.create(
                    organization_id=variant.organization_id, variant=variant, serial=serial,
                    status=SerialStatus.IN_STOCK, location=line.location,
                )  # fmt: skip
                continue
            if record.status == SerialStatus.IN_STOCK:
                raise StockError(f"Serial {serial} is already in stock.", "serial_in_stock")
            record.status = SerialStatus.IN_STOCK
            record.location = line.location
            record.save(update_fields=["status", "location", "updated_at"])
        return
    # Outgoing, or a move between buckets: each serial must be here now.
    for serial in line.serials:
        record = existing.get(serial)
        if (
            record is None
            or record.status != SerialStatus.IN_STOCK
            or record.location_id != line.location.pk
        ):
            raise StockError(
                f"Serial {serial} is not in stock at {line.location}.", "serial_not_here"
            )
    new_status = _SERIAL_OUT_STATUS.get(line.movement_type)  # type: ignore[call-overload]
    if line.quantity < 0 and new_status is not None:
        for serial in line.serials:
            record = existing[serial]
            record.status = new_status
            record.location = None
            record.save(update_fields=["status", "location", "updated_at"])


def post_movements(
    lines: Sequence[MovementLine],
    *,
    user: Any,
    document: DocumentRef | None = None,
) -> list[StockMovement]:
    """Post ``lines`` atomically. Raises ``StockError``/``InsufficientStock``."""
    if not lines:
        raise StockError("Nothing to post.")
    document = document or DocumentRef()
    for line in lines:
        line.serials = clean_serials(line.serials)
        _validate(line)
    request_id = get_request_id() or ""
    movements: list[StockMovement] = []
    with transaction.atomic():
        balances = _lock_balances(lines)
        costs = _lock_costs(lines)
        for index, line in enumerate(lines):
            balance = balances[
                (line.location.pk, line.variant.pk, line.lot.pk if line.lot else None)
            ]
            current = getattr(balance, line.bucket)
            after = current + line.quantity
            if after < 0:
                raise InsufficientStock(
                    f"Not enough {line.variant.sku} at {line.location}: "
                    f"{current} {Bucket(line.bucket).label.lower()}, {-line.quantity} needed."
                )
            if line.bucket == Bucket.RESERVED and after > balance.on_hand:
                raise InsufficientStock(
                    f"Only {balance.available} of {line.variant.sku} is available at "
                    f"{line.location}."
                )
            if line.bucket == Bucket.ON_HAND and after < balance.reserved:
                raise InsufficientStock(
                    f"{line.variant.sku} at {line.location}: {balance.reserved} is reserved; "
                    f"release reservations before removing it."
                )
            unit_cost, value = ZERO, ZERO
            if line.bucket in VALUED_BUCKETS:
                unit_cost, value = _value(line, costs[line.variant.pk], movements, index)
                cost = costs[line.variant.pk]
                cost.quantity += line.quantity
                cost.value += value
                if cost.quantity < 0 or cost.value < 0:
                    raise InsufficientStock(
                        f"{line.variant.sku}: the organization holds less stock than this "
                        "change removes."
                    )
            setattr(balance, line.bucket, after)
            _apply_serials(line)
            movements.append(
                StockMovement.objects.create(
                    organization_id=line.variant.organization_id,
                    warehouse_id=line.location.warehouse_id,
                    location=line.location,
                    variant=line.variant,
                    lot=line.lot,
                    movement_type=line.movement_type,
                    bucket=line.bucket,
                    quantity=line.quantity,
                    unit_cost=unit_cost,
                    value=value,
                    bucket_balance_after=after,
                    document_type=document.type,
                    document_id=str(document.id),
                    document_number=document.number,
                    reversal_of=line.reversal_of,
                    serials=line.serials,
                    note=line.note[:255],
                    posted_by=user if getattr(user, "is_authenticated", False) else None,
                    request_id=request_id,
                )  # fmt: skip
            )
        for balance in balances.values():
            balance.save()
        for cost in costs.values():
            cost.save()
        if any(m.value for m in movements):
            # The accounting journal for this change is posted from the outbox.
            from apps.accounting.models import EventKind
            from apps.accounting.outbox import enqueue

            enqueue(
                movements[0].organization_id,
                EventKind.STOCK,
                movements[0].pk,
                number=document.number,
                payload={"movement_ids": [m.pk for m in movements]},
            )
    return movements


def _value(
    line: MovementLine, cost: VariantCost, posted: list[StockMovement], index: int
) -> tuple[Decimal, Decimal]:
    """(unit cost, signed value) of a valued line at weighted average cost."""
    if line.mirror_of is not None:
        if not 0 <= line.mirror_of < index:
            raise StockError("mirror_of must point to an earlier line.")
        source = posted[line.mirror_of]
        return source.unit_cost, -source.value
    average = q_price(cost.value / cost.quantity) if cost.quantity > 0 else None
    if line.quantity > 0:
        if line.value is not None:
            value = q_value(line.value)
            return q_price(value / line.quantity), value
        unit_cost = line.unit_cost
        if unit_cost is None:
            unit_cost = average if average is not None else (line.variant.standard_cost or ZERO)
        unit_cost = q_price(unit_cost)
        if unit_cost < 0:
            raise StockError("Unit cost cannot be negative.")
        return unit_cost, q_value(line.quantity * unit_cost)
    # Issues leave at the average; the last units take whatever value remains.
    if average is None:
        return ZERO, ZERO
    if -line.quantity >= cost.quantity:
        return average, -cost.value
    return average, -q_value(-line.quantity * average)


def move_between_buckets(
    *,
    location: StockLocation,
    variant: ProductVariant,
    quantity: Decimal,
    from_bucket: str,
    to_bucket: str,
    movement_type: str,
    lot: Lot | None = None,
    serials: list[str] | None = None,
    note: str = "",
) -> list[MovementLine]:
    """Two lines that move stock between buckets without changing its value."""
    serials = serials or []
    return [
        MovementLine(location, variant, -quantity, movement_type, from_bucket, lot,
                     serials=serials, note=note),
        MovementLine(location, variant, quantity, movement_type, to_bucket, lot,
                     serials=serials, note=note, mirror_of=0),
    ]  # fmt: skip


# --- Reversal ----------------------------------------------------------------------

REVERSIBLE_TYPES = {
    MovementType.OPENING,
    MovementType.ADJUSTMENT_IN,
    MovementType.ADJUSTMENT_OUT,
}


def reverse_movement(movement: StockMovement, *, user: Any, reason: str) -> StockMovement:
    """Post the opposite of ``movement``. The original stays as it was."""
    if movement.movement_type not in REVERSIBLE_TYPES:
        raise StockError(
            "Only opening stock and adjustments can be reversed here; use the document "
            "that created this movement (return, transfer or stocktake).",
            "not_reversible",
        )
    if movement.serials:
        raise StockError("Serialised movements are corrected with an adjustment.", "not_reversible")
    if StockMovement.objects.filter(reversal_of=movement).exists():
        raise StockError("This movement has already been reversed.", "already_reversed")
    line = MovementLine(
        movement.location, movement.variant, -movement.quantity, MovementType.REVERSAL,
        movement.bucket, movement.lot, note=reason, reversal_of=movement,
    )  # fmt: skip
    if movement.quantity > 0:
        pass  # removing stock: valued at the average like any issue
    else:
        line.value = -movement.value  # putting stock back at the value it left with
    try:
        (posted,) = post_movements(
            [line],
            user=user,
            document=DocumentRef(movement.document_type, movement.document_id,
                                 movement.document_number),
        )  # fmt: skip
    except IntegrityError as exc:  # reversed concurrently
        raise StockError("This movement has already been reversed.", "already_reversed") from exc
    return posted


# --- Reservations ------------------------------------------------------------------


def reserve(
    *,
    location: StockLocation,
    variant: ProductVariant,
    quantity: Decimal,
    reference: str,
    user: Any,
    lot: Lot | None = None,
    note: str = "",
) -> StockReservation:
    if quantity <= 0:
        raise StockError("Reserve a quantity greater than zero.", "invalid_quantity")
    with transaction.atomic():
        reservation = StockReservation.objects.create(
            organization_id=variant.organization_id, warehouse_id=location.warehouse_id,
            location=location, variant=variant, lot=lot, quantity=quantity,
            reference=reference, note=note, created_by=user,
        )  # fmt: skip
        post_movements(
            [MovementLine(location, variant, quantity, MovementType.RESERVE, Bucket.RESERVED, lot,
                          note=reference)],
            user=user,
            document=DocumentRef("reservation", str(reservation.pk), reference),
        )  # fmt: skip
    return reservation


def release(reservation: StockReservation, *, user: Any, consumed: bool = False) -> None:
    with transaction.atomic():
        locked = StockReservation.objects.select_for_update().get(pk=reservation.pk)
        if locked.status != ReservationStatus.ACTIVE:
            raise StockError("This reservation is no longer active.", "reservation_closed")
        post_movements(
            [MovementLine(locked.location, locked.variant, -locked.quantity,
                          MovementType.UNRESERVE, Bucket.RESERVED, locked.lot,
                          note=locked.reference)],
            user=user,
            document=DocumentRef("reservation", str(locked.pk), locked.reference),
        )  # fmt: skip
        locked.status = ReservationStatus.CONSUMED if consumed else ReservationStatus.RELEASED
        locked.save(update_fields=["status", "updated_at"])
        reservation.status = locked.status


# --- Reconciliation ----------------------------------------------------------------


@dataclass(frozen=True)
class Discrepancy:
    kind: str  # "balance" or "cost"
    key: str
    expected: Decimal
    actual: Decimal


def reconcile(organization_id: Any) -> list[Discrepancy]:
    """Rebuild balances and average costs from the ledger and list any differences."""
    problems: list[Discrepancy] = []
    sums: dict[tuple[Any, Any, Any, str], Decimal] = {}
    for row in (
        StockMovement.objects.filter(organization_id=organization_id)
        .values("location_id", "variant_id", "lot_id", "bucket")
        .annotate(total=Sum("quantity"))
    ):
        key = (row["location_id"], row["variant_id"], row["lot_id"], row["bucket"])
        sums[key] = row["total"]
    seen = set()
    for balance in StockBalance.objects.filter(organization_id=organization_id):
        for bucket in Bucket.values:
            key = (balance.location_id, balance.variant_id, balance.lot_id, bucket)
            seen.add(key)
            expected = sums.get(key, ZERO)
            actual = getattr(balance, bucket)
            if expected != actual:
                problems.append(Discrepancy("balance", _label(key), expected, actual))
    for key, total in sums.items():
        if key not in seen and total != 0:
            problems.append(Discrepancy("balance", _label(key), total, ZERO))

    valued = (
        StockMovement.objects.filter(organization_id=organization_id, bucket__in=VALUED_BUCKETS)
        .values("variant_id")
        .annotate(qty=Sum("quantity"), value=Sum("value"))
    )
    by_variant = {row["variant_id"]: row for row in valued}
    for cost in VariantCost.objects.filter(organization_id=organization_id):
        row = by_variant.pop(cost.variant_id, {"qty": ZERO, "value": ZERO})
        if row["qty"] != cost.quantity:
            problems.append(Discrepancy("cost_quantity", str(cost.variant_id), row["qty"],
                                        cost.quantity))  # fmt: skip
        if row["value"] != cost.value:
            problems.append(Discrepancy("cost_value", str(cost.variant_id), row["value"],
                                        cost.value))  # fmt: skip
    for variant_id, row in by_variant.items():
        if row["qty"] or row["value"]:
            problems.append(Discrepancy("cost_quantity", str(variant_id), row["qty"], ZERO))
    return problems


def _label(key: tuple[Any, Any, Any, str]) -> str:
    location, variant, lot, bucket = key
    return f"location={location} variant={variant} lot={lot or '-'} bucket={bucket}"


# --- Read helpers --------------------------------------------------------------------


def on_hand_by_warehouse(
    variant_ids: Iterable[Any], warehouse_ids: Iterable[Any]
) -> dict[tuple[Any, Any], dict[str, Decimal]]:
    rows = (
        StockBalance.objects.filter(variant_id__in=list(variant_ids),
                                    warehouse_id__in=list(warehouse_ids))
        .values("warehouse_id", "variant_id")
        .annotate(on_hand=Sum("on_hand"), reserved=Sum("reserved"),
                  quarantine=Sum("quarantine"), damaged=Sum("damaged"))
    )  # fmt: skip
    return {(r["warehouse_id"], r["variant_id"]): r for r in rows}


def nonzero_balances() -> Q:
    return ~Q(on_hand=0) | ~Q(reserved=0) | ~Q(quarantine=0) | ~Q(damaged=0)
