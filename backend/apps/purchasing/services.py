"""Purchasing workflows. API views check *where* a user may act; these functions
enforce the rules that hold for everyone (states, thresholds, segregation of
duties, over-receipt, three-way matching)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any

from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone

from apps.accounting.models import EventKind
from apps.accounting.outbox import enqueue
from apps.catalog.models import ProductVariant, UnitOfMeasure
from apps.catalog.services import ConversionError, conversion_factor, validate_quantity
from apps.core.decimals import q_money, q_price, q_quantity
from apps.inventory.models import MovementType
from apps.inventory.services import (
    DocumentRef,
    MovementLine,
    StockError,
    clean_serials,
    default_location,
    post_movements,
    resolve_lot,
)
from apps.organizations.models import StockLocation, Warehouse
from apps.organizations.numbering import next_number
from apps.suppliers.models import Supplier, SupplierProduct

from .models import (
    GoodsReceipt,
    GoodsReceiptLine,
    InvoiceStatus,
    OrderStatus,
    PurchaseOrder,
    PurchaseOrderLine,
    PurchaseRequest,
    PurchaseRequestLine,
    PurchasingPolicy,
    RequestStatus,
    SupplierInvoice,
    SupplierInvoiceLine,
    SupplierReturn,
    SupplierReturnLine,
)

ZERO = Decimal(0)
HUNDRED = Decimal(100)


class PurchasingError(StockError):
    default_code = "purchasing_error"


def policy_for(organization_id: Any) -> PurchasingPolicy:
    policy, _ = PurchasingPolicy.objects.get_or_create(organization_id=organization_id)
    return policy


def _locked(model: Any, pk: Any) -> Any:
    return model.objects.select_for_update().get(pk=pk)


def _require_status(doc: Any, *allowed: str) -> None:
    if doc.status not in allowed:
        raise PurchasingError(
            f"{doc.number} is {doc.get_status_display().lower()}; this step is not allowed now.",
            "invalid_status",
        )


def _not_creator(doc: Any, user: Any, what: str) -> None:
    if doc.created_by_id == user.pk:
        raise PurchasingError(f"Another person must approve your {what}.", "self_approval")


# --- Amounts ---------------------------------------------------------------------


def net_unit_price(line: PurchaseOrderLine) -> Decimal:
    """Price per order unit after the line discount, order currency."""
    return q_price(line.unit_price * (HUNDRED - line.discount_percent) / HUNDRED)


def line_total(line: PurchaseOrderLine) -> Decimal:
    return q_money(line.quantity * line.unit_price * (HUNDRED - line.discount_percent) / HUNDRED)


def order_total(order: PurchaseOrder) -> Decimal:
    return sum((line_total(ln) for ln in order.lines.all()), ZERO)


# --- Purchase requests -----------------------------------------------------------


@dataclass
class RequestLineInput:
    variant: ProductVariant
    quantity: Decimal
    note: str = ""


def create_request(
    *, warehouse: Warehouse, lines: Sequence[RequestLineInput], user: Any,
    needed_by: date | None = None, note: str = "",
) -> PurchaseRequest:  # fmt: skip
    if not lines:
        raise PurchasingError("Add at least one item.", "no_lines")
    with transaction.atomic():
        request = PurchaseRequest.objects.create(
            organization_id=warehouse.organization_id,
            number=next_number(warehouse.organization_id, "PR"),
            warehouse=warehouse, needed_by=needed_by, note=note, created_by=user,
        )  # fmt: skip
        for item in lines:
            if item.quantity <= 0 or q_quantity(item.quantity) != item.quantity:
                raise PurchasingError("Quantities must be positive.", "invalid_quantity")
            PurchaseRequestLine.objects.create(
                request=request, variant=item.variant, quantity=item.quantity, note=item.note
            )
    return request


def submit_request(request: PurchaseRequest, *, user: Any) -> PurchaseRequest:
    with transaction.atomic():
        request = _locked(PurchaseRequest, request.pk)
        _require_status(request, RequestStatus.DRAFT)
        request.status = RequestStatus.SUBMITTED
        request.save(update_fields=["status", "updated_at"])
    return request


def decide_request(request: PurchaseRequest, *, user: Any, approve: bool) -> PurchaseRequest:
    with transaction.atomic():
        request = _locked(PurchaseRequest, request.pk)
        _require_status(request, RequestStatus.SUBMITTED)
        _not_creator(request, user, "purchase request")
        request.status = RequestStatus.APPROVED if approve else RequestStatus.REJECTED
        request.decided_by = user
        request.decided_at = timezone.now()
        request.save(update_fields=["status", "decided_by", "decided_at", "updated_at"])
    return request


def convert_request(request: PurchaseRequest, *, supplier: Supplier, user: Any) -> PurchaseOrder:
    """Turn an approved request into a draft order, in the supplier's pack units when known."""
    with transaction.atomic():
        request = _locked(PurchaseRequest, request.pk)
        _require_status(request, RequestStatus.APPROVED)
        lines = []
        for rl in request.lines.select_related("variant__product__base_unit"):
            reference = SupplierProduct.objects.filter(
                supplier=supplier, variant=rl.variant
            ).first()
            unit, factor = rl.variant.product.base_unit, Decimal(1)
            if reference and reference.purchase_unit and reference.purchase_unit_factor:
                packs = rl.quantity / reference.purchase_unit_factor
                if packs == packs.to_integral_value():
                    unit, factor = reference.purchase_unit, reference.purchase_unit_factor
            price = reference.last_cost if reference and reference.last_cost is not None else None
            if price is None:
                price = (rl.variant.purchase_price or ZERO) * factor
            lines.append(OrderLineInput(rl.variant, unit, q_quantity(rl.quantity / factor),
                                        q_price(price), note=rl.note))  # fmt: skip
        order = create_order(
            supplier=supplier, warehouse=request.warehouse, lines=lines, user=user,
            note=f"From {request.number}",
        )  # fmt: skip
        request.status = RequestStatus.ORDERED
        request.purchase_order = order
        request.save(update_fields=["status", "purchase_order", "updated_at"])
    return order


# --- Purchase orders -------------------------------------------------------------


@dataclass
class OrderLineInput:
    variant: ProductVariant
    unit: UnitOfMeasure
    quantity: Decimal
    unit_price: Decimal
    discount_percent: Decimal = ZERO
    note: str = ""


def _write_lines(order: PurchaseOrder, lines: Sequence[OrderLineInput]) -> None:
    if not lines:
        raise PurchasingError("Add at least one item.", "no_lines")
    for item in lines:
        if item.variant.organization_id != order.organization_id:
            raise PurchasingError("Unknown item.")
        try:
            validate_quantity(item.quantity, item.unit)
            factor = conversion_factor(item.variant.product, item.unit, "purchase")
        except ConversionError as exc:
            raise PurchasingError(str(exc), "invalid_unit") from exc
        if item.unit_price < 0 or not ZERO <= item.discount_percent <= HUNDRED:
            raise PurchasingError("Check the price and discount.", "invalid_price")
        PurchaseOrderLine.objects.create(
            order=order, variant=item.variant, unit=item.unit, factor=factor,
            quantity=item.quantity, unit_price=q_price(item.unit_price),
            discount_percent=item.discount_percent, note=item.note,
        )  # fmt: skip


def create_order(
    *, supplier: Supplier, warehouse: Warehouse, lines: Sequence[OrderLineInput], user: Any,
    currency: str | None = None, exchange_rate: Decimal = Decimal(1),
    expected_date: date | None = None, note: str = "", supplier_reference: str = "",
) -> PurchaseOrder:  # fmt: skip
    if supplier.organization_id != warehouse.organization_id:
        raise PurchasingError("Unknown supplier.")
    if not supplier.is_active:
        raise PurchasingError(f"{supplier.name} is archived.", "supplier_archived")
    if exchange_rate <= 0:
        raise PurchasingError("The exchange rate must be greater than zero.", "invalid_rate")
    with transaction.atomic():
        order = PurchaseOrder.objects.create(
            organization_id=warehouse.organization_id,
            number=next_number(warehouse.organization_id, "PO"),
            supplier=supplier, warehouse=warehouse,
            currency=(currency or supplier.currency).upper(), exchange_rate=exchange_rate,
            expected_date=expected_date, note=note, supplier_reference=supplier_reference,
            created_by=user,
        )  # fmt: skip
        _write_lines(order, lines)
    return order


def replace_order_lines(
    order: PurchaseOrder, lines: Sequence[OrderLineInput], *, user: Any
) -> PurchaseOrder:
    with transaction.atomic():
        order = _locked(PurchaseOrder, order.pk)
        _require_status(order, OrderStatus.DRAFT)
        order.lines.all().delete()
        _write_lines(order, lines)
        order.save(update_fields=["updated_at"])
    return order


def submit_order(order: PurchaseOrder, *, user: Any) -> PurchaseOrder:
    """Send for approval; orders within the threshold are approved at once."""
    with transaction.atomic():
        order = _locked(PurchaseOrder, order.pk)
        _require_status(order, OrderStatus.DRAFT)
        if not order.lines.exists():
            raise PurchasingError("Add at least one item.", "no_lines")
        total = order_total(order) * order.exchange_rate
        order.submitted_at = timezone.now()
        if total <= policy_for(order.organization_id).approval_threshold:
            order.status = OrderStatus.APPROVED
            order.auto_approved = True
            order.approved_at = order.submitted_at
        else:
            order.status = OrderStatus.PENDING_APPROVAL
        order.save(update_fields=["status", "submitted_at", "auto_approved", "approved_at",
                                  "updated_at"])  # fmt: skip
    return order


def decide_order(order: PurchaseOrder, *, user: Any, approve: bool) -> PurchaseOrder:
    """Approve, or send back to draft. Not by the person who raised the order."""
    with transaction.atomic():
        order = _locked(PurchaseOrder, order.pk)
        _require_status(order, OrderStatus.PENDING_APPROVAL)
        _not_creator(order, user, "purchase order")
        if approve:
            order.status = OrderStatus.APPROVED
            order.approved_by = user
            order.approved_at = timezone.now()
        else:
            order.status = OrderStatus.DRAFT
        order.save(update_fields=["status", "approved_by", "approved_at", "updated_at"])
    return order


def cancel_order(order: PurchaseOrder, *, user: Any) -> PurchaseOrder:
    with transaction.atomic():
        order = _locked(PurchaseOrder, order.pk)
        _require_status(order, OrderStatus.DRAFT, OrderStatus.PENDING_APPROVAL,
                        OrderStatus.APPROVED)  # fmt: skip
        if order.lines.filter(received_quantity__gt=0).exists():
            raise PurchasingError("Goods were received; close the order instead.", "has_receipts")
        order.status = OrderStatus.CANCELLED
        order.save(update_fields=["status", "updated_at"])
    return order


def close_order(order: PurchaseOrder, *, user: Any) -> PurchaseOrder:
    """Stop waiting for the rest of a partially received order."""
    with transaction.atomic():
        order = _locked(PurchaseOrder, order.pk)
        _require_status(order, OrderStatus.PARTIALLY_RECEIVED, OrderStatus.APPROVED)
        order.status = OrderStatus.CLOSED
        order.save(update_fields=["status", "updated_at"])
    return order


# --- Goods receipts --------------------------------------------------------------


@dataclass
class ReceiptLineInput:
    order_line_id: Any
    quantity: Decimal = ZERO  # accepted, order unit
    rejected_quantity: Decimal = ZERO
    rejection_reason: str = ""
    lot_number: str = ""
    expiry_date: date | None = None
    serials: list[str] = field(default_factory=list)


def receive_goods(
    order: PurchaseOrder, *, lines: Sequence[ReceiptLineInput], user: Any,
    location: StockLocation | None = None, freight: Decimal = ZERO,
    delivery_note: str = "", note: str = "",
) -> GoodsReceipt:  # fmt: skip
    """Record a delivery: accepted goods enter stock at landed cost; rejects do not."""
    if freight < 0:
        raise PurchasingError("Freight cannot be negative.", "invalid_freight")
    with transaction.atomic():
        order = _locked(PurchaseOrder, order.pk)
        _require_status(order, OrderStatus.APPROVED, OrderStatus.PARTIALLY_RECEIVED)
        location = location or default_location(order.warehouse)
        if location.warehouse_id != order.warehouse_id:
            raise PurchasingError("Receive into a location of the order's warehouse.",
                                  "wrong_location")  # fmt: skip
        order_lines = {
            str(ln.pk): ln
            for ln in PurchaseOrderLine.objects.select_for_update(of=("self",))
            .filter(order=order)
            .select_related("variant__product", "unit")
        }
        items = [i for i in lines if i.quantity or i.rejected_quantity]
        if not items:
            raise PurchasingError("Enter a quantity received or rejected.", "no_lines")
        if len({str(i.order_line_id) for i in items}) != len(items):
            raise PurchasingError("Each order line can appear once per receipt.", "duplicate_line")
        prepared = []
        for item in items:
            ol = order_lines.get(str(item.order_line_id))
            if ol is None:
                raise PurchasingError("That line is not on this order.", "unknown_line")
            for qty in (item.quantity, item.rejected_quantity):
                if qty < 0:
                    raise PurchasingError("Quantities cannot be negative.", "invalid_quantity")
                if qty:
                    try:
                        validate_quantity(qty, ol.unit)
                    except ConversionError as exc:
                        raise PurchasingError(str(exc), "invalid_quantity") from exc
            outstanding = ol.quantity - ol.received_quantity
            if item.quantity > outstanding:
                raise PurchasingError(
                    f"{ol.variant.sku}: only {outstanding} {ol.unit.code} is outstanding.",
                    "over_receipt",
                )
            if item.rejected_quantity and not item.rejection_reason.strip():
                raise PurchasingError("Give a reason for rejected goods.", "reason_required")
            base = item.quantity * ol.factor
            if q_quantity(base) != base:
                raise PurchasingError(
                    f"{ol.variant.sku}: {item.quantity} {ol.unit.code} is not a whole number "
                    "of base units to 4 places; receive in the base unit.",
                    "inexact_quantity",
                )
            net = item.quantity * net_unit_price(ol) * order.exchange_rate
            prepared.append((item, ol, base, net))

        receipt = GoodsReceipt.objects.create(
            organization_id=order.organization_id,
            number=next_number(order.organization_id, "GRN"),
            purchase_order=order, warehouse=order.warehouse, location=location,
            delivery_note=delivery_note, freight=q_price(freight), note=note, received_by=user,
        )  # fmt: skip
        # Freight is shared by value; the last accepted line takes the rounding remainder.
        total_net = sum((p[3] for p in prepared if p[0].quantity), ZERO)
        accepted = [p for p in prepared if p[0].quantity]
        freight_left = q_price(freight)
        movements: list[MovementLine] = []
        rows: list[GoodsReceiptLine] = []
        for item, ol, base, net in prepared:
            lot = None
            value = ZERO
            if item.quantity:
                lot = resolve_lot(ol.variant, item.lot_number, create=True)
                if lot is not None and item.expiry_date and lot.expiry_date is None:
                    lot.expiry_date = item.expiry_date
                    lot.save(update_fields=["expiry_date", "updated_at"])
                if item is accepted[-1][0]:
                    share = freight_left
                elif total_net:
                    share = q_price(q_price(freight) * net / total_net)
                else:
                    share = q_price(q_price(freight) / len(accepted))
                freight_left -= share
                value = q_price(net + share)
                movements.append(MovementLine(
                    location, ol.variant, base, MovementType.PURCHASE_RECEIPT, lot=lot,
                    value=value, serials=clean_serials(item.serials),
                    note=f"{order.number} {order.supplier.code}",
                ))  # fmt: skip
            row = GoodsReceiptLine.objects.create(
                receipt=receipt, order_line=ol, quantity=item.quantity,
                rejected_quantity=item.rejected_quantity,
                rejection_reason=item.rejection_reason.strip(), lot=lot,
                serials=clean_serials(item.serials), base_quantity=base,
                landed_unit_cost=q_price(value / base) if base else ZERO, value=value,
            )  # fmt: skip
            rows.append(row)
            ol.received_quantity += item.quantity
            ol.rejected_quantity += item.rejected_quantity
            ol.save(update_fields=["received_quantity", "rejected_quantity", "updated_at"])
        if movements:
            post_movements(
                movements, user=user,
                document=DocumentRef("goods_receipt", str(receipt.pk), receipt.number),
            )  # fmt: skip
        complete = all(ln.received_quantity >= ln.quantity for ln in order_lines.values())
        order.status = OrderStatus.RECEIVED if complete else OrderStatus.PARTIALLY_RECEIVED
        order.save(update_fields=["status", "updated_at"])
    return receipt


# --- Supplier invoices -----------------------------------------------------------


@dataclass
class InvoiceLineInput:
    order_line_id: Any
    quantity: Decimal
    unit_price: Decimal  # after discount, order currency


def record_invoice(
    order: PurchaseOrder, *, supplier_invoice_number: str, invoice_date: date,
    lines: Sequence[InvoiceLineInput], user: Any, due_date: date | None = None, note: str = "",
) -> SupplierInvoice:  # fmt: skip
    """Enter a supplier bill and match it: billed quantity ≤ received, price within tolerance."""
    number = supplier_invoice_number.strip()
    if not number:
        raise PurchasingError("Enter the supplier's invoice number.", "invoice_number_required")
    if not lines:
        raise PurchasingError("Add at least one line.", "no_lines")
    tolerance = policy_for(order.organization_id).price_tolerance_percent
    with transaction.atomic():
        order = _locked(PurchaseOrder, order.pk)
        if order.status in (OrderStatus.DRAFT, OrderStatus.PENDING_APPROVAL,
                            OrderStatus.CANCELLED):  # fmt: skip
            raise PurchasingError("Only approved orders can be invoiced.", "invalid_status")
        order_lines = {str(ln.pk): ln for ln in order.lines.select_related("variant", "unit")}
        mismatches: list[dict[str, str]] = []
        total = ZERO
        prepared = []
        for item in lines:
            ol = order_lines.get(str(item.order_line_id))
            if ol is None:
                raise PurchasingError("That line is not on this order.", "unknown_line")
            if item.quantity <= 0 or item.unit_price < 0:
                raise PurchasingError("Check quantities and prices.", "invalid_quantity")
            already = (
                SupplierInvoiceLine.objects.filter(order_line=ol)
                .exclude(invoice__status=InvoiceStatus.CANCELLED)
                .aggregate(s=Sum("quantity"))["s"]
                or ZERO
            )
            if already + item.quantity > ol.received_quantity:
                mismatches.append({
                    "sku": ol.variant.sku, "kind": "quantity",
                    "message": f"Billed {already + item.quantity} {ol.unit.code} in total; "
                               f"received {ol.received_quantity}.",
                })  # fmt: skip
            expected = net_unit_price(ol)
            allowed = expected * tolerance / HUNDRED
            if abs(item.unit_price - expected) > allowed:
                mismatches.append({
                    "sku": ol.variant.sku, "kind": "price",
                    "message": f"Billed {q_price(item.unit_price)} per {ol.unit.code}; "
                               f"ordered at {expected}.",
                })  # fmt: skip
            total += q_money(item.quantity * item.unit_price)
            prepared.append((ol, item))
        try:
            with transaction.atomic():
                invoice = SupplierInvoice.objects.create(
                    organization_id=order.organization_id,
                    number=next_number(order.organization_id, "SINV"),
                    supplier=order.supplier, purchase_order=order,
                    supplier_invoice_number=number, invoice_date=invoice_date,
                    due_date=due_date, total=total, mismatches=mismatches, note=note,
                    status=InvoiceStatus.MISMATCH if mismatches else InvoiceStatus.MATCHED,
                    created_by=user,
                )  # fmt: skip
        except IntegrityError as exc:
            raise PurchasingError(
                f"Invoice {number} from {order.supplier.name} is already recorded.",
                "duplicate_invoice",
            ) from exc
        for ol, item in prepared:
            SupplierInvoiceLine.objects.create(
                invoice=invoice, order_line=ol, quantity=item.quantity,
                unit_price=q_price(item.unit_price),
            )  # fmt: skip
        if invoice.status == InvoiceStatus.MATCHED:
            enqueue(invoice.organization_id, EventKind.SUPPLIER_INVOICE, invoice.pk,
                    number=invoice.number)  # fmt: skip
    return invoice


def accept_invoice(invoice: SupplierInvoice, *, user: Any) -> SupplierInvoice:
    """Accept a mismatched invoice. Not by the person who entered it."""
    with transaction.atomic():
        invoice = _locked(SupplierInvoice, invoice.pk)
        _require_status(invoice, InvoiceStatus.MISMATCH)
        _not_creator(invoice, user, "invoice")
        invoice.status = InvoiceStatus.ACCEPTED
        invoice.accepted_by = user
        invoice.save(update_fields=["status", "accepted_by", "updated_at"])
        enqueue(invoice.organization_id, EventKind.SUPPLIER_INVOICE, invoice.pk,
                number=invoice.number)  # fmt: skip
    return invoice


def cancel_invoice(invoice: SupplierInvoice, *, user: Any) -> SupplierInvoice:
    with transaction.atomic():
        invoice = _locked(SupplierInvoice, invoice.pk)
        _require_status(invoice, InvoiceStatus.MATCHED, InvoiceStatus.MISMATCH)
        was_posted = invoice.status == InvoiceStatus.MATCHED
        invoice.status = InvoiceStatus.CANCELLED
        invoice.save(update_fields=["status", "updated_at"])
        if was_posted:
            enqueue(invoice.organization_id, EventKind.SUPPLIER_INVOICE_CANCEL, invoice.pk,
                    number=invoice.number)  # fmt: skip
    return invoice


# --- Supplier returns ------------------------------------------------------------


@dataclass
class ReturnLineInput:
    variant: ProductVariant
    quantity: Decimal  # base units
    location: StockLocation | None = None
    lot_number: str = ""
    serials: list[str] = field(default_factory=list)


def return_to_supplier(
    *, supplier: Supplier, warehouse: Warehouse, lines: Sequence[ReturnLineInput], reason: str,
    user: Any, purchase_order: PurchaseOrder | None = None,
) -> SupplierReturn:  # fmt: skip
    if not reason.strip():
        raise PurchasingError("Give a reason for the return.", "reason_required")
    if not lines:
        raise PurchasingError("Add at least one item.", "no_lines")
    if purchase_order is not None and (
        purchase_order.supplier_id != supplier.pk or purchase_order.warehouse_id != warehouse.pk
    ):
        raise PurchasingError("The order is for another supplier or warehouse.", "wrong_order")
    with transaction.atomic():
        doc = SupplierReturn.objects.create(
            organization_id=warehouse.organization_id,
            number=next_number(warehouse.organization_id, "RTN"),
            supplier=supplier, warehouse=warehouse, purchase_order=purchase_order,
            reason=reason.strip(), created_by=user,
        )  # fmt: skip
        movements, rows = [], []
        for item in lines:
            if item.quantity <= 0:
                raise PurchasingError("Quantities must be positive.", "invalid_quantity")
            location = item.location or default_location(warehouse)
            if location.warehouse_id != warehouse.pk:
                raise PurchasingError("Return from a location of this warehouse.",
                                      "wrong_location")  # fmt: skip
            lot = resolve_lot(item.variant, item.lot_number, create=False)
            serials = clean_serials(item.serials)
            movements.append(MovementLine(location, item.variant, -item.quantity,
                                          MovementType.SUPPLIER_RETURN, lot=lot, serials=serials,
                                          note=f"{supplier.code}: {reason.strip()}"[:255]))  # noqa: E501  # fmt: skip
            rows.append(SupplierReturnLine(supplier_return=doc, variant=item.variant,
                                           location=location, lot=lot, quantity=item.quantity,
                                           serials=serials))  # fmt: skip
        posted = post_movements(
            movements, user=user, document=DocumentRef("supplier_return", str(doc.pk), doc.number)
        )
        for row, movement in zip(rows, posted, strict=True):
            row.unit_cost = movement.unit_cost
            row.value = -movement.value
            row.save()
    return doc
