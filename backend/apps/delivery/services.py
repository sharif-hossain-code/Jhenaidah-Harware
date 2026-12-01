"""Fulfilment and delivery workflows (ADR-0010).

Every workflow locks the online order first, then the pick list or delivery, so two
staff members acting on the same order are serialized.

Quantities, per order line and in base units:

* ``picked_quantity``: taken off the shelves and staged for delivery.
* ``delivered_quantity``: received by the customer; the stock is issued.
* *on open deliveries*: picked goods planned on, or out on, a delivery.
* *ready to ship* = picked - delivered - on open deliveries.

Stock stays reserved until it is delivered, so the reservations still active for a
line always add up to ``base_quantity - delivered_quantity``.
"""

from __future__ import annotations

import datetime
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import UploadedFile
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.accounting.models import EventKind
from apps.accounting.outbox import enqueue
from apps.audit.services import record_event
from apps.inventory.models import Bucket, MovementType, ReservationStatus, StockReservation
from apps.inventory.services import DocumentRef, MovementLine, post_movements, release, reserve
from apps.organizations.numbering import next_number
from apps.shop import notifications
from apps.shop import services as shop
from apps.shop.models import (
    FulfilmentMethod,
    FulfilmentStatus,
    NotificationKind,
    OnlineOrder,
    OnlineOrderLine,
    OrderPaymentStatus,
    OrderStatus,
)

from .models import (
    OPEN_DELIVERY_STATUSES,
    Delivery,
    DeliveryEvent,
    DeliveryLine,
    DeliverySlot,
    DeliveryStatus,
    Driver,
    FailureReason,
    PickList,
    PickListLine,
    PickListStatus,
    ProofOfDelivery,
    Vehicle,
)

ZERO = Decimal(0)

SLOT_AR = {
    DeliverySlot.MORNING: "صباحاً (8:00 إلى 12:00)",
    DeliverySlot.AFTERNOON: "ظهراً (12:00 إلى 16:00)",
    DeliverySlot.EVENING: "مساءً (16:00 إلى 20:00)",
}

FAILURE_AR = {
    FailureReason.NOBODY_AT_SITE: "لم يكن أحد في الموقع",
    FailureReason.WRONG_ADDRESS: "لم يتم العثور على العنوان",
    FailureReason.ACCESS: "تعذر الوصول إلى الموقع",
    FailureReason.REFUSED: "رفض العميل استلام البضاعة",
    FailureReason.DAMAGED: "تلفت البضاعة أثناء النقل",
    FailureReason.VEHICLE: "مشكلة في المركبة",
    FailureReason.OTHER: "سبب آخر",
}

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
JPEG_MAGIC = b"\xff\xd8\xff"


class DeliveryConflict(shop.ShopConflict):
    pass


# --- Quantities ------------------------------------------------------------------


def on_open_deliveries(lines: list[OnlineOrderLine]) -> dict[Any, Decimal]:
    rows = (
        DeliveryLine.objects.filter(
            order_line__in=lines, delivery__status__in=OPEN_DELIVERY_STATUSES
        )
        .values("order_line")
        .annotate(total=Sum("quantity"))
    )
    return {r["order_line"]: r["total"] for r in rows}


def ready_to_ship(order: OnlineOrder) -> dict[Any, Decimal]:
    lines = list(order.lines.all())
    planned = on_open_deliveries(lines)
    return {
        line.pk: line.picked_quantity - line.delivered_quantity - planned.get(line.pk, ZERO)
        for line in lines
    }


def _active_reservations(line: OnlineOrderLine) -> list[StockReservation]:
    """The line's active reservations, in the order they were made (FIFO)."""
    ids = [uuid.UUID(str(a["reservation"])) for a in line.allocations]
    found = {
        r.pk: r
        for r in StockReservation.objects.select_for_update(of=("self",))
        .filter(pk__in=ids, status=ReservationStatus.ACTIVE)
        .select_related("location", "variant", "lot")
    }
    return [found[pk] for pk in ids if pk in found]


# --- Guards -----------------------------------------------------------------------


def _require_deliverable(order: OnlineOrder) -> None:
    if order.fulfilment_method != FulfilmentMethod.DELIVERY:
        raise DeliveryConflict(
            "This order is collected by the customer. Use ready and hand over.", "not_delivery"
        )
    if order.status != OrderStatus.CONFIRMED or order.payment_status != OrderPaymentStatus.PAID:
        raise DeliveryConflict("The order must be paid and open.", "not_ready")


def _lock_delivery(delivery: Delivery) -> tuple[OnlineOrder, Delivery]:
    order = shop.lock_order(delivery.order_id)
    locked = (
        Delivery.objects.select_for_update(of=("self",))
        .select_related("driver", "vehicle", "zone", "warehouse")
        .get(pk=delivery.pk)
    )
    return order, locked


def _event(delivery: Delivery, user: Any, note: str = "") -> None:
    DeliveryEvent.objects.create(
        delivery=delivery,
        status=delivery.status,
        note=note[:300],
        user=user if getattr(user, "is_authenticated", False) else None,
    )


def _audit(action: str, delivery: Delivery, user: Any, request: Any, **meta: Any) -> None:
    record_event(
        action,
        actor=user,
        organization_id=delivery.organization_id,
        branch_id=delivery.order.branch_id,
        entity=delivery,
        request=request,
        metadata={"number": delivery.number, "order": delivery.order.number, **meta},
    )


def _details(delivery: Delivery, **extra: str) -> dict[str, str]:
    slot = DeliverySlot(delivery.slot) if delivery.slot else None
    return {
        "delivery": delivery.number,
        "date": delivery.scheduled_date.isoformat() if delivery.scheduled_date else "",
        "slot_en": str(slot.label) if slot else "",
        "slot_ar": SLOT_AR.get(slot, "") if slot else "",
        "driver": delivery.driver.name if delivery.driver else "",
        "driver_phone": delivery.driver.phone if delivery.driver else "",
        **extra,
    }


# --- Pick lists -------------------------------------------------------------------


def create_pick_list(order: OnlineOrder, *, user: Any, request: Any = None) -> PickList:
    """List what is still to pick for the order, from the locations its stock is
    reserved at."""
    with transaction.atomic():
        order = shop.lock_order(order.pk)
        _require_deliverable(order)
        if PickList.objects.filter(order=order, status=PickListStatus.OPEN).exists():
            raise DeliveryConflict("This order already has a pick list to finish.", "pick_open")
        todo: list[tuple[OnlineOrderLine, StockReservation, Decimal]] = []
        for line in order.lines.order_by("line_no"):
            remaining = line.base_quantity - line.picked_quantity
            if remaining <= 0:
                continue
            # Picked but not yet delivered goods are still reserved; skip them.
            skip = line.picked_quantity - line.delivered_quantity
            for reservation in _active_reservations(line):
                quantity = reservation.quantity
                if skip >= quantity:
                    skip -= quantity
                    continue
                quantity -= skip
                skip = ZERO
                take = min(quantity, remaining)
                todo.append((line, reservation, take))
                remaining -= take
                if remaining <= 0:
                    break
        if not todo:
            raise DeliveryConflict("Everything on this order is already picked.", "nothing_to_pick")
        pick_list = PickList.objects.create(
            organization_id=order.organization_id,
            number=next_number(order.organization_id, "PICK"),
            order=order,
            warehouse=order.warehouse,
            created_by=user,
        )
        PickListLine.objects.bulk_create(
            [
                PickListLine(
                    pick_list=pick_list,
                    order_line=line,
                    reservation=reservation,
                    location=reservation.location,
                    lot=reservation.lot,
                    quantity=quantity,
                )
                for line, reservation, quantity in todo
            ]
        )
        record_event(
            "pick_list.created",
            actor=user,
            organization_id=order.organization_id,
            branch_id=order.branch_id,
            entity=pick_list,
            request=request,
            metadata={"number": pick_list.number, "order": order.number},
        )
    return pick_list


def confirm_pick(
    pick_list: PickList,
    *,
    picked: Mapping[str, Decimal] | None,
    user: Any,
    note: str = "",
    request: Any = None,
) -> PickList:
    """Record what was picked. ``picked`` maps pick line ids to quantities; lines left
    out were picked in full. A short pick leaves the rest reserved for a later pick."""
    with transaction.atomic():
        order = shop.lock_order(pick_list.order_id)
        pick_list = PickList.objects.select_for_update().get(pk=pick_list.pk)
        if pick_list.status != PickListStatus.OPEN:
            raise DeliveryConflict("This pick list is already closed.", "pick_closed")
        _require_deliverable(order)
        lines = list(pick_list.lines.select_related("order_line"))
        known = {str(line.pk) for line in lines}
        unknown = set((picked or {}).keys()) - known
        if unknown:
            raise shop.ShopError("A picked line is not on this pick list.", "unknown_line")
        for line in lines:
            quantity = (picked or {}).get(str(line.pk), line.quantity)
            if quantity < 0 or quantity > line.quantity:
                raise shop.ShopError(
                    "Pick between zero and the listed quantity.", "invalid_quantity"
                )
            line.picked_quantity = quantity
            line.save(update_fields=["picked_quantity", "updated_at"])
            order_line = OnlineOrderLine.objects.select_for_update().get(pk=line.order_line_id)
            order_line.picked_quantity += quantity
            order_line.save(update_fields=["picked_quantity", "updated_at"])
        pick_list.status = PickListStatus.PICKED
        pick_list.picked_by = user
        pick_list.picked_at = timezone.now()
        pick_list.note = note[:300]
        pick_list.save(update_fields=["status", "picked_by", "picked_at", "note", "updated_at"])
        short = [str(line.pk) for line in lines if line.picked_quantity < line.quantity]
        record_event(
            "pick_list.picked",
            actor=user,
            organization_id=order.organization_id,
            branch_id=order.branch_id,
            entity=pick_list,
            request=request,
            metadata={"number": pick_list.number, "order": order.number, "short_lines": short},
        )
    return pick_list


def cancel_pick_list(
    pick_list: PickList, *, user: Any, reason: str = "", request: Any = None
) -> PickList:
    with transaction.atomic():
        shop.lock_order(pick_list.order_id)
        pick_list = PickList.objects.select_for_update().get(pk=pick_list.pk)
        if pick_list.status != PickListStatus.OPEN:
            raise DeliveryConflict("This pick list is already closed.", "pick_closed")
        pick_list.status = PickListStatus.CANCELLED
        pick_list.note = reason[:300]
        pick_list.save(update_fields=["status", "note", "updated_at"])
        record_event(
            "pick_list.cancelled",
            actor=user,
            organization_id=pick_list.organization_id,
            branch_id=pick_list.order.branch_id,
            entity=pick_list,
            request=request,
            metadata={"number": pick_list.number, "reason": reason},
        )
    return pick_list


# --- Deliveries -------------------------------------------------------------------


def plan_delivery(
    order: OnlineOrder,
    *,
    quantities: Mapping[str, Decimal] | None = None,
    user: Any,
    request: Any = None,
) -> Delivery:
    """Plan a delivery of picked goods. ``quantities`` maps order line ids to base
    quantities; by default everything picked and not yet planned goes."""
    with transaction.atomic():
        order = shop.lock_order(order.pk)
        _require_deliverable(order)
        lines = {str(line.pk): line for line in order.lines.select_related("variant")}
        ready = ready_to_ship(order)
        if quantities is None:
            wanted = {k: ready[line.pk] for k, line in lines.items() if ready[line.pk] > 0}
        else:
            unknown = set(quantities) - set(lines)
            if unknown:
                raise shop.ShopError("A line is not on this order.", "unknown_line")
            wanted = {k: v for k, v in quantities.items() if v != 0}
        if not wanted:
            raise DeliveryConflict(
                "Nothing is picked and waiting. Pick the goods first.", "nothing_to_ship"
            )
        for k, quantity in wanted.items():
            if quantity < 0 or quantity > ready[lines[k].pk]:
                raise DeliveryConflict(
                    "Only picked goods that are not already on a delivery can be sent.",
                    "not_picked",
                )
        weight = sum(
            (quantity * (lines[k].variant.weight_kg or ZERO) for k, quantity in wanted.items()),
            ZERO,
        )
        delivery = Delivery.objects.create(
            organization_id=order.organization_id,
            number=next_number(order.organization_id, "DLV"),
            order=order,
            warehouse=order.warehouse,
            zone=order.delivery_zone,
            weight_kg=Decimal(weight).quantize(Decimal("0.001")),
            created_by=user,
        )
        DeliveryLine.objects.bulk_create(
            [
                DeliveryLine(delivery=delivery, order_line=lines[k], quantity=quantity)
                for k, quantity in wanted.items()
            ]
        )
        _event(delivery, user)
        _audit("delivery.planned", delivery, user, request)
    return delivery


@dataclass(frozen=True)
class Assignment:
    scheduled_date: datetime.date
    slot: str
    driver: Driver
    vehicle: Vehicle


def schedule(
    delivery: Delivery, assignment: Assignment, *, user: Any, request: Any = None
) -> Delivery:
    """Assign the crew and the time. Also reschedules a failed delivery."""
    with transaction.atomic():
        order, delivery = _lock_delivery(delivery)
        _require_deliverable(order)
        if delivery.status not in (
            DeliveryStatus.PLANNED,
            DeliveryStatus.SCHEDULED,
            DeliveryStatus.FAILED,
        ):
            raise DeliveryConflict("This delivery can no longer be scheduled.", "not_schedulable")
        a = assignment
        if a.scheduled_date < timezone.localdate():
            raise shop.ShopError("Choose today or a later date.", "date_in_past")
        # The order's branch: a central warehouse may have no branch of its own.
        branch_id = order.branch_id
        if not a.driver.is_active or a.driver.organization_id != delivery.organization_id:
            raise shop.ShopError("Choose an active driver.", "invalid_driver")
        if not a.vehicle.is_active or a.vehicle.organization_id != delivery.organization_id:
            raise shop.ShopError("Choose an active vehicle.", "invalid_vehicle")
        if a.driver.branch_id != branch_id or a.vehicle.branch_id != branch_id:
            raise shop.ShopError(
                "The driver and vehicle must belong to the order's branch.",
                "wrong_branch",
            )
        # Lock the vehicle row so two schedulers cannot overfill it together.
        Vehicle.objects.select_for_update().get(pk=a.vehicle.pk)
        loaded = (
            Delivery.objects.filter(
                vehicle=a.vehicle,
                scheduled_date=a.scheduled_date,
                slot=a.slot,
                status__in=[DeliveryStatus.SCHEDULED, DeliveryStatus.OUT_FOR_DELIVERY],
            )
            .exclude(pk=delivery.pk)
            .aggregate(total=Sum("weight_kg"))["total"]
            or ZERO
        )
        if loaded + delivery.weight_kg > a.vehicle.capacity_kg:
            raise DeliveryConflict(
                f"{a.vehicle.plate_number} carries {a.vehicle.capacity_kg} kg; "
                f"{loaded} kg is already booked for that slot.",
                "over_capacity",
            )
        rescheduled = delivery.status == DeliveryStatus.FAILED
        delivery.scheduled_date = a.scheduled_date
        delivery.slot = a.slot
        delivery.driver = a.driver
        delivery.vehicle = a.vehicle
        delivery.status = DeliveryStatus.SCHEDULED
        delivery.save(
            update_fields=["scheduled_date", "slot", "driver", "vehicle", "status", "updated_at"]
        )
        _event(
            delivery,
            user,
            f"{a.scheduled_date.isoformat()} {a.slot}, {a.driver.name}, {a.vehicle.plate_number}",
        )
        _audit(
            "delivery.rescheduled" if rescheduled else "delivery.scheduled",
            delivery,
            user,
            request,
            date=a.scheduled_date.isoformat(),
            slot=a.slot,
            driver=str(a.driver.pk),
            vehicle=str(a.vehicle.pk),
        )
        notifications.queue(
            order,
            NotificationKind.DELIVERY_SCHEDULED,
            key=f"{delivery.number}:{a.scheduled_date.isoformat()}:{a.slot}",
            details=_details(delivery),
        )
    return delivery


def dispatch(delivery: Delivery, *, user: Any, request: Any = None) -> Delivery:
    with transaction.atomic():
        order, delivery = _lock_delivery(delivery)
        _require_deliverable(order)
        if delivery.status != DeliveryStatus.SCHEDULED:
            raise DeliveryConflict("Schedule the delivery before dispatching it.", "not_scheduled")
        delivery.status = DeliveryStatus.OUT_FOR_DELIVERY
        delivery.attempts += 1
        delivery.dispatched_at = timezone.now()
        delivery.save(update_fields=["status", "attempts", "dispatched_at", "updated_at"])
        _event(delivery, user)
        _audit("delivery.dispatched", delivery, user, request, attempt=delivery.attempts)
        notifications.queue(
            order,
            NotificationKind.OUT_FOR_DELIVERY,
            key=f"{delivery.number}:{delivery.attempts}",
            details=_details(delivery),
        )
    return delivery


@dataclass
class Proof:
    recipient_name: str
    signature: UploadedFile | None = None
    photo: UploadedFile | None = None
    note: str = ""
    latitude: Decimal | None = None
    longitude: Decimal | None = None


def _read_image(upload: UploadedFile | None, label: str) -> bytes | None:
    if upload is None:
        return None
    if upload.size is not None and upload.size > settings.PROOF_MAX_BYTES:
        raise shop.ShopError(f"The {label} is larger than 5 MB.", "file_too_large")
    data = upload.read(settings.PROOF_MAX_BYTES + 1)
    if len(data) > settings.PROOF_MAX_BYTES:
        raise shop.ShopError(f"The {label} is larger than 5 MB.", "file_too_large")
    if not (data.startswith(PNG_MAGIC) or data.startswith(JPEG_MAGIC)):
        raise shop.ShopError(f"The {label} must be a PNG or JPEG image.", "invalid_image")
    return data


def _extension(data: bytes) -> str:
    return "png" if data.startswith(PNG_MAGIC) else "jpg"


def complete(
    delivery: Delivery,
    proof: Proof,
    *,
    delivered: Mapping[str, Decimal] | None = None,
    user: Any,
    request: Any = None,
) -> Delivery:
    """The customer received the goods. ``delivered`` maps delivery line ids to what
    was accepted; lines left out were accepted in full. Goods not accepted come back
    to the warehouse, still picked and reserved, ready for another delivery."""
    name = proof.recipient_name.strip()
    if not name:
        raise shop.ShopError("Enter who received the goods.", "recipient_required")
    signature = _read_image(proof.signature, "signature")
    photo = _read_image(proof.photo, "photo")
    if not signature and not photo:
        raise shop.ShopError("Add the recipient's signature or a photo.", "proof_required")
    with transaction.atomic():
        order, delivery = _lock_delivery(delivery)
        if delivery.status != DeliveryStatus.OUT_FOR_DELIVERY:
            raise DeliveryConflict(
                "Only a delivery that is out for delivery can be confirmed.", "not_out"
            )
        if order.status != OrderStatus.CONFIRMED:
            raise DeliveryConflict("The order is no longer open.", "not_ready")
        lines = list(delivery.lines.select_related("order_line"))
        unknown = set((delivered or {}).keys()) - {str(line.pk) for line in lines}
        if unknown:
            raise shop.ShopError("A line is not on this delivery.", "unknown_line")
        movements: list[MovementLine] = []
        recognised: list[dict[str, str]] = []
        for line in lines:
            quantity = (delivered or {}).get(str(line.pk), line.quantity)
            if quantity < 0 or quantity > line.quantity:
                raise shop.ShopError(
                    "Enter between zero and the quantity sent.", "invalid_quantity"
                )
            line.delivered_quantity = quantity
            line.save(update_fields=["delivered_quantity", "updated_at"])
            if quantity > 0:
                order_line = OnlineOrderLine.objects.select_for_update().get(pk=line.order_line_id)
                movements += _consume(order_line, quantity, user=user, reference=order.number)
                before = order_line.delivered_quantity
                order_line.delivered_quantity += quantity
                recognised.append({
                    "order_line": str(order_line.pk),
                    "before": str(before),
                    "after": str(order_line.delivered_quantity),
                })  # fmt: skip
                order_line.save(update_fields=["delivered_quantity", "allocations", "updated_at"])
        if not movements:
            raise shop.ShopError(
                "Nothing was accepted. Record a failed delivery instead.", "nothing_delivered"
            )
        post_movements(
            movements,
            user=user,
            document=DocumentRef("delivery", str(delivery.pk), delivery.number),
        )
        record = ProofOfDelivery(
            delivery=delivery,
            recipient_name=name[:100],
            note=proof.note[:300],
            latitude=proof.latitude,
            longitude=proof.longitude,
            recorded_by=user if getattr(user, "is_authenticated", False) else None,
        )
        if signature:
            record.signature.save(
                f"{delivery.number}-signature.{_extension(signature)}",
                ContentFile(signature),
                save=False,
            )
        if photo:
            record.photo.save(
                f"{delivery.number}-photo.{_extension(photo)}", ContentFile(photo), save=False
            )
        record.save()
        # The delivery charge is earned with the first delivery that hands goods over.
        first = (
            not Delivery.objects.filter(order=order, status=DeliveryStatus.DELIVERED)
            .exclude(pk=delivery.pk)
            .exists()
        )
        delivery.status = DeliveryStatus.DELIVERED
        delivery.delivered_at = timezone.now()
        delivery.save(update_fields=["status", "delivered_at", "updated_at"])
        enqueue(
            order.organization_id,
            EventKind.DELIVERY,
            delivery.pk,
            number=delivery.number,
            payload={
                "lines": recognised,
                "fee": str(order.delivery_fee if first else 0),
            },
        )
        short = [str(line.pk) for line in lines if line.delivered_quantity < line.quantity]
        _event(delivery, user, f"Received by {name}" + (" (part refused)" if short else ""))
        _audit("delivery.delivered", delivery, user, request, recipient=name, short_lines=short)
        _update_order_fulfilment(order, user)
        notifications.queue(
            order,
            NotificationKind.DELIVERED,
            key=delivery.number,
            details=_details(delivery, recipient=name),
        )
    return delivery


def _consume(
    line: OnlineOrderLine, quantity: Decimal, *, user: Any, reference: str
) -> list[MovementLine]:
    """Consume ``quantity`` of the line's reservations, oldest first, and return the
    sales issue lines. A reservation used in part is consumed and its remainder
    reserved again at the same place."""
    remaining = quantity
    movements: list[MovementLine] = []
    allocations = list(line.allocations)
    for reservation in _active_reservations(line):
        if remaining <= 0:
            break
        take = min(reservation.quantity, remaining)
        release(reservation, user=user, consumed=True)
        if take < reservation.quantity:
            rest = reserve(
                location=reservation.location,
                variant=reservation.variant,
                quantity=reservation.quantity - take,
                lot=reservation.lot,
                reference=reference,
                user=user,
                note="Online order, remainder after a partial delivery",
            )
            allocations.append(
                {
                    "reservation": str(rest.pk),
                    "location": str(rest.location_id),
                    "location_code": rest.location.code,
                    "lot": str(rest.lot_id) if rest.lot_id else None,
                    "lot_number": rest.lot.lot_number if rest.lot else None,
                    "quantity": str(rest.quantity),
                }
            )
        movements.append(
            MovementLine(
                reservation.location,
                reservation.variant,
                -take,
                MovementType.SALES_ISSUE,
                Bucket.ON_HAND,
                reservation.lot,
                note=reference,
            )
        )
        remaining -= take
    if remaining > 0:
        raise DeliveryConflict(
            "The stock reserved for this order does not cover the delivery.", "not_reserved"
        )
    line.allocations = allocations
    return movements


def _update_order_fulfilment(order: OnlineOrder, user: Any) -> None:
    lines = list(order.lines.all())
    if all(line.delivered_quantity >= line.base_quantity for line in lines):
        order.fulfilment_status = FulfilmentStatus.FULFILLED
        order.status = OrderStatus.COMPLETED
        order.fulfilled_at = timezone.now()
        order.fulfilled_by = user if getattr(user, "is_authenticated", False) else None
    elif any(line.delivered_quantity > 0 for line in lines):
        order.fulfilment_status = FulfilmentStatus.PARTIALLY_FULFILLED
    order.save(
        update_fields=["fulfilment_status", "status", "fulfilled_at", "fulfilled_by", "updated_at"]
    )


def fail(
    delivery: Delivery, *, reason: str, note: str = "", user: Any, request: Any = None
) -> Delivery:
    """The goods could not be delivered and come back. They stay picked and reserved;
    the delivery can be rescheduled."""
    if reason not in FailureReason.values:
        raise shop.ShopError("Choose why the delivery failed.", "invalid_reason")
    if reason == FailureReason.OTHER and not note.strip():
        raise shop.ShopError("Describe what happened.", "note_required")
    with transaction.atomic():
        order, delivery = _lock_delivery(delivery)
        if delivery.status != DeliveryStatus.OUT_FOR_DELIVERY:
            raise DeliveryConflict("Only a delivery that is out can fail.", "not_out")
        delivery.status = DeliveryStatus.FAILED
        delivery.failure_reason = reason
        delivery.failure_note = note.strip()[:300]
        delivery.save(update_fields=["status", "failure_reason", "failure_note", "updated_at"])
        _event(delivery, user, f"{FailureReason(reason).label}. {note}".strip())
        _audit("delivery.failed", delivery, user, request, reason=reason, note=note)
        notifications.queue(
            order,
            NotificationKind.DELIVERY_FAILED,
            key=f"{delivery.number}:{delivery.attempts}",
            details=_details(
                delivery,
                reason_en=str(FailureReason(reason).label),
                reason_ar=FAILURE_AR[FailureReason(reason)],
            ),
        )
    return delivery


def cancel(delivery: Delivery, *, reason: str, user: Any, request: Any = None) -> Delivery:
    """Take a delivery off the plan. Its goods stay picked and can go on another."""
    with transaction.atomic():
        _, delivery = _lock_delivery(delivery)
        _cancel_locked(delivery, reason=reason, user=user)
        _audit("delivery.cancelled", delivery, user, request, reason=reason)
    return delivery


def _cancel_locked(delivery: Delivery, *, reason: str, user: Any) -> None:
    if delivery.status == DeliveryStatus.OUT_FOR_DELIVERY:
        raise DeliveryConflict(
            "This delivery is on the road. Record its outcome first.", "out_for_delivery"
        )
    if delivery.status not in (
        DeliveryStatus.PLANNED,
        DeliveryStatus.SCHEDULED,
        DeliveryStatus.FAILED,
    ):
        raise DeliveryConflict("This delivery is already closed.", "delivery_closed")
    delivery.status = DeliveryStatus.CANCELLED
    delivery.cancel_reason = reason[:200]
    delivery.save(update_fields=["status", "cancel_reason", "updated_at"])
    _event(delivery, user, reason)


def close_for_order(order: OnlineOrder, *, user: Any, reason: str) -> None:
    """The order is being cancelled, refunded or expired: close its open pick lists and
    deliveries. Called with the order locked."""
    PickList.objects.filter(order=order, status=PickListStatus.OPEN).update(
        status=PickListStatus.CANCELLED, note=reason[:300], updated_at=timezone.now()
    )
    for delivery in Delivery.objects.select_for_update().filter(
        order=order, status__in=OPEN_DELIVERY_STATUSES
    ):
        _cancel_locked(delivery, reason=reason, user=user)
