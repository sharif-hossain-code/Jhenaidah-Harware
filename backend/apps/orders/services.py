"""Quotations, sales orders and invoices on account (ADR-0012)."""

from __future__ import annotations

import datetime
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from types import SimpleNamespace
from typing import Any, cast

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import APIException, PermissionDenied

from apps.access.services import has_permission
from apps.accounting.models import EventKind
from apps.accounting.outbox import enqueue
from apps.accounting.posting import business_today
from apps.audit.services import record_event
from apps.catalog.models import Tracking
from apps.core.decimals import q_money, q_price, q_quantity
from apps.customers.models import Customer, CustomerAddress, CustomerContact
from apps.inventory.models import Bucket, Lot, MovementType, ReservationStatus, StockReservation
from apps.inventory.services import (
    DocumentRef,
    MovementLine,
    StockError,
    post_movements,
    release,
    reserve,
)
from apps.organizations.models import Branch, StockLocation, Warehouse
from apps.organizations.numbering import next_number
from apps.sales.models import Disposition
from apps.sales.services import LineInput, PricedLine, SaleError, allocate_stock, price_lines

from . import credit
from .models import (
    OrderStatus,
    Quotation,
    QuotationLine,
    QuotationStatus,
    SalesCreditNote,
    SalesCreditNoteLine,
    SalesInvoice,
    SalesInvoiceLine,
    SalesOrder,
    SalesOrderLine,
)

ZERO = Decimal(0)
DEFAULT_VALIDITY_DAYS = 14


class OrderError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "order_error"

    def __init__(self, detail: str, code: str | None = None) -> None:
        super().__init__(detail, code or self.default_code)


class OrderConflict(OrderError):
    status_code = status.HTTP_409_CONFLICT  # type: ignore[assignment]
    default_code = "order_conflict"


# --- Inputs ------------------------------------------------------------------------


@dataclass
class DocumentInput:
    customer: Customer
    branch: Branch
    warehouse: Warehouse
    lines: list[LineInput]
    contact: CustomerContact | None = None
    address: CustomerAddress | None = None
    project_name: str = ""
    customer_reference: str = ""
    payment_terms_days: int | None = None  # None: the customer's terms
    terms: str = ""
    note: str = ""
    valid_until: datetime.date | None = None  # quotations only


@dataclass
class InvoiceLineInput:
    order_line: SalesOrderLine
    quantity: Decimal


@dataclass
class _Totals:
    subtotal: Decimal = ZERO
    total: Decimal = ZERO
    lines: list[tuple[Decimal, Decimal]] = field(default_factory=list)


def _list_amount(resolved_unit_price: Decimal, quantity: Decimal, line_total: Decimal) -> Decimal:
    """The line at list price. A price raised above the list counts as the list price,
    so a discount is never negative."""
    return max(q_money(resolved_unit_price * quantity), line_total)


def _check_header(data: DocumentInput, user: Any) -> None:
    org = data.branch.organization_id
    customer = data.customer
    if customer.organization_id != org or data.warehouse.organization_id != org:
        raise OrderError("Customer or warehouse not found.", "not_found")
    if not customer.is_active:
        raise OrderError("This customer is archived.", "customer_inactive")
    if not data.warehouse.is_active:
        raise OrderError("This warehouse is archived.", "warehouse_inactive")
    if data.contact is not None and data.contact.customer_id != customer.pk:
        raise OrderError("The contact is not one of this customer's.", "invalid_contact")
    if data.address is not None and data.address.customer_id != customer.pk:
        raise OrderError("The address is not one of this customer's.", "invalid_address")
    if not has_permission(user, "sales.create", branch=data.branch):
        raise PermissionDenied("You cannot sell for this branch.")
    for line in data.lines:
        if line.variant.product.tracking == Tracking.SERIAL:
            raise OrderError(
                f"{line.variant.sku} is serial-tracked; sell it at the till.", "serial_item"
            )


def _header_values(data: DocumentInput) -> dict[str, Any]:
    customer = data.customer
    terms = (
        customer.payment_terms_days if data.payment_terms_days is None else data.payment_terms_days
    )
    if not (0 <= terms <= 365):
        raise OrderError("Payment terms are between 0 and 365 days.", "invalid_terms")
    return {
        "branch": data.branch,
        "warehouse": data.warehouse,
        "customer": customer,
        "contact": data.contact,
        "address": data.address,
        "customer_name": customer.name,
        "address_text": data.address.as_text() if data.address else "",
        "project_name": data.project_name.strip(),
        "customer_reference": data.customer_reference.strip(),
        "payment_terms_days": terms,
        "terms": data.terms.strip(),
        "note": data.note.strip(),
        "currency": data.branch.organization.currency,
    }


def _line_values(p: PricedLine) -> dict[str, Any]:
    q = p.quote
    return {
        "variant": p.input.variant,
        "unit_id": q.unit_id,
        "description": f"{q.product_name} ({q.sku})",
        "quantity": q.quantity,
        "factor": q.factor,
        "base_quantity": q.base_quantity,
        "resolved_unit_price": q.resolved_unit_price,
        "unit_price": q.unit_price,
        "line_total": q.line_total,
        "price_snapshot": q.as_snapshot(),
    }


def _set_totals(doc: Quotation | SalesOrder, lines: Sequence[Any]) -> None:
    subtotal = sum(
        (_list_amount(ln.resolved_unit_price, ln.quantity, ln.line_total) for ln in lines), ZERO
    )
    total = sum((ln.line_total for ln in lines), ZERO)
    doc.subtotal, doc.total, doc.discount_total = subtotal, total, subtotal - total


def _audit(action: str, doc: Any, user: Any, request: Any, **meta: Any) -> None:
    record_event(
        action, actor=user, organization_id=doc.organization_id, branch_id=doc.branch_id,
        entity=doc, request=request, metadata={"number": doc.number, **meta},
    )  # fmt: skip


# --- Quotations --------------------------------------------------------------------


def _write_quotation_lines(quotation: Quotation, data: DocumentInput, user: Any) -> None:
    priced, _ = price_lines(
        branch=data.branch, customer=data.customer, lines=data.lines, user=user, enforce=False
    )
    rows = [
        QuotationLine(
            quotation=quotation, line_no=i + 1, needs_approval=p.needs_approval, **_line_values(p)
        )
        for i, p in enumerate(priced)
    ]
    QuotationLine.objects.bulk_create(rows)
    quotation.needs_approval = any(p.needs_approval for p in priced)
    _set_totals(quotation, rows)


def create_quotation(data: DocumentInput, *, user: Any, request: Any = None) -> Quotation:
    try:
        _check_header(data, user)
        with transaction.atomic():
            today = business_today()
            valid_until = data.valid_until or today + datetime.timedelta(DEFAULT_VALIDITY_DAYS)
            if valid_until < today:
                raise OrderError(
                    "The quotation must be valid until today or later.", "invalid_validity"
                )
            quotation = Quotation(
                organization_id=data.branch.organization_id,
                number=next_number(data.branch.organization_id, "QT"),
                valid_until=valid_until,
                created_by=user,
                **_header_values(data),
            )
            quotation.save()
            _write_quotation_lines(quotation, data, user)
            quotation.save()
            _audit("quotation.created", quotation, user, request, total=str(quotation.total))
    except SaleError as exc:
        raise OrderError(str(exc.detail), exc.get_codes()) from exc  # type: ignore[arg-type]
    return quotation


def _lock_quotation(quotation: Quotation) -> Quotation:
    return Quotation.objects.select_for_update().select_related("branch").get(pk=quotation.pk)


def _require(quotation: Quotation, *allowed: str, action: str) -> None:
    if quotation.status not in allowed:
        raise OrderConflict(
            f"A {quotation.get_status_display().lower()} quotation cannot be {action}.",
            "invalid_status",
        )


def update_quotation(
    quotation: Quotation, data: DocumentInput, *, user: Any, request: Any = None
) -> Quotation:
    """Change a draft: header and lines are replaced and priced again."""
    try:
        _check_header(data, user)
        with transaction.atomic():
            quotation = _lock_quotation(quotation)
            _require(quotation, QuotationStatus.DRAFT, action="changed")
            if data.customer.pk != quotation.customer_id:
                raise OrderError("A quotation's customer cannot change.", "customer_changed")
            for key, value in _header_values(data).items():
                setattr(quotation, key, value)
            if data.valid_until is not None:
                if data.valid_until < business_today():
                    raise OrderError(
                        "The quotation must be valid until today or later.", "invalid_validity"
                    )
                quotation.valid_until = data.valid_until
            quotation.lines.all().delete()
            _write_quotation_lines(quotation, data, user)
            quotation.save()
            _audit("quotation.updated", quotation, user, request, total=str(quotation.total))
    except SaleError as exc:
        raise OrderError(str(exc.detail), exc.get_codes()) from exc  # type: ignore[arg-type]
    return quotation


def submit_quotation(quotation: Quotation, *, user: Any, request: Any = None) -> Quotation:
    """Finish a draft. Prices the maker may give are approved at once; others wait."""
    with transaction.atomic():
        quotation = _lock_quotation(quotation)
        _require(quotation, QuotationStatus.DRAFT, action="submitted")
        if not quotation.lines.exists():
            raise OrderError("Add at least one item.", "empty")
        now = timezone.now()
        quotation.submitted_at, quotation.submitted_by = now, user
        if quotation.needs_approval:
            quotation.status = QuotationStatus.PENDING_APPROVAL
        else:
            quotation.status = QuotationStatus.APPROVED
            quotation.approved_at = now
            quotation.approval_note = "Standard prices; no approval needed."
        quotation.save()
        _audit("quotation.submitted", quotation, user, request, status=quotation.status)
    return quotation


def approve_quotation(
    quotation: Quotation, *, user: Any, note: str = "", request: Any = None
) -> Quotation:
    with transaction.atomic():
        quotation = _lock_quotation(quotation)
        _require(quotation, QuotationStatus.PENDING_APPROVAL, action="approved")
        branch = quotation.branch
        if not has_permission(user, "sales.approve", branch=branch):
            raise PermissionDenied("You cannot approve quotations for this branch.")
        for line in quotation.lines.filter(needs_approval=True):
            minimum = line.price_snapshot.get("minimum_unit_price")
            if not has_permission(user, "sales.discount", branch=branch) or (
                minimum is not None
                and line.unit_price < Decimal(minimum)
                and not has_permission(user, "pricing.override_minimum", branch=branch)
            ):
                raise PermissionDenied(f"Line {line.line_no} is priced below what you may approve.")
        quotation.status = QuotationStatus.APPROVED
        quotation.approved_at, quotation.approved_by = timezone.now(), user
        quotation.approval_note = note.strip()[:300]
        quotation.save()
        _audit("quotation.approved", quotation, user, request, note=quotation.approval_note)
    return quotation


def reject_quotation(
    quotation: Quotation, *, user: Any, reason: str, request: Any = None
) -> Quotation:
    if not reason.strip():
        raise OrderError("Give a reason.", "reason_required")
    with transaction.atomic():
        quotation = _lock_quotation(quotation)
        _require(quotation, QuotationStatus.PENDING_APPROVAL, action="rejected")
        if not has_permission(user, "sales.approve", branch=quotation.branch):
            raise PermissionDenied("You cannot approve quotations for this branch.")
        quotation.status = QuotationStatus.REJECTED
        quotation.rejected_reason = reason.strip()[:300]
        quotation.save()
        _audit("quotation.rejected", quotation, user, request, reason=quotation.rejected_reason)
    return quotation


def revise_quotation(quotation: Quotation, *, user: Any, request: Any = None) -> Quotation:
    """Back to draft so it can be changed. Any approval is withdrawn."""
    with transaction.atomic():
        quotation = _lock_quotation(quotation)
        _require(
            quotation,
            QuotationStatus.PENDING_APPROVAL,
            QuotationStatus.APPROVED,
            QuotationStatus.REJECTED,
            action="revised",
        )
        quotation.status = QuotationStatus.DRAFT
        quotation.approved_at = quotation.approved_by = None
        quotation.approval_note = quotation.rejected_reason = ""
        quotation.submitted_at = quotation.submitted_by = None
        quotation.save()
        _audit("quotation.revised", quotation, user, request)
    return quotation


def accept_quotation(
    quotation: Quotation, *, user: Any, customer_reference: str = "", request: Any = None
) -> Quotation:
    """The customer accepted. Only an approved quotation that is still valid."""
    with transaction.atomic():
        quotation = _lock_quotation(quotation)
        _require(quotation, QuotationStatus.APPROVED, action="accepted")
        if quotation.valid_until < business_today():
            raise OrderConflict(
                f"This quotation expired on {quotation.valid_until}. Revise it to price it again.",
                "quotation_expired",
            )
        quotation.status = QuotationStatus.ACCEPTED
        quotation.accepted_at, quotation.accepted_by = timezone.now(), user
        if customer_reference.strip():
            quotation.customer_reference = customer_reference.strip()[:60]
        quotation.save()
        _audit("quotation.accepted", quotation, user, request)
    return quotation


def cancel_quotation(
    quotation: Quotation, *, user: Any, reason: str, request: Any = None
) -> Quotation:
    if not reason.strip():
        raise OrderError("Give a reason.", "reason_required")
    with transaction.atomic():
        quotation = _lock_quotation(quotation)
        _require(
            quotation,
            QuotationStatus.DRAFT,
            QuotationStatus.PENDING_APPROVAL,
            QuotationStatus.APPROVED,
            QuotationStatus.ACCEPTED,
            QuotationStatus.REJECTED,
            action="cancelled",
        )
        quotation.status = QuotationStatus.CANCELLED
        quotation.cancelled_reason = reason.strip()[:300]
        quotation.save()
        _audit("quotation.cancelled", quotation, user, request, reason=quotation.cancelled_reason)
    return quotation


def convert_quotation(quotation: Quotation, *, user: Any, request: Any = None) -> SalesOrder:
    """An accepted quotation becomes one draft sales order with the same lines, units,
    quantities and prices. Nothing is priced again."""
    with transaction.atomic():
        quotation = _lock_quotation(quotation)
        if quotation.status == QuotationStatus.CONVERTED:
            raise OrderConflict("This quotation is already a sales order.", "already_converted")
        _require(quotation, QuotationStatus.ACCEPTED, action="converted")
        if not has_permission(user, "sales.create", branch=quotation.branch):
            raise PermissionDenied("You cannot sell for this branch.")
        header = {
            name: getattr(quotation, name)
            for name in (
                "organization_id", "branch_id", "warehouse_id", "customer_id", "contact_id",
                "address_id", "customer_name", "address_text", "project_name",
                "customer_reference", "payment_terms_days", "terms", "note", "currency",
                "subtotal", "discount_total", "total",
            )
        }  # fmt: skip
        order = SalesOrder.objects.create(
            number=next_number(quotation.organization_id, "SO"),
            quotation=quotation,
            created_by=user,
            **header,
        )
        SalesOrderLine.objects.bulk_create([
            SalesOrderLine(
                order=order,
                quotation_line=line,
                line_no=line.line_no,
                variant_id=line.variant_id,
                unit_id=line.unit_id,
                description=line.description,
                quantity=line.quantity,
                factor=line.factor,
                base_quantity=line.base_quantity,
                resolved_unit_price=line.resolved_unit_price,
                unit_price=line.unit_price,
                line_total=line.line_total,
                price_snapshot=line.price_snapshot,
            )
            for line in quotation.lines.all()
        ])  # fmt: skip
        quotation.status = QuotationStatus.CONVERTED
        quotation.save(update_fields=["status", "updated_at"])
        _audit("quotation.converted", quotation, user, request, order=order.number)
        _audit("sales_order.created", order, user, request, quotation=quotation.number,
               total=str(order.total))  # fmt: skip
    return order


# --- Sales orders ------------------------------------------------------------------


def create_order(data: DocumentInput, *, user: Any, request: Any = None) -> SalesOrder:
    """A sales order typed in the ERP. Prices the user may not give are refused."""
    try:
        _check_header(data, user)
        with transaction.atomic():
            priced, _ = price_lines(
                branch=data.branch, customer=data.customer, lines=data.lines, user=user,
                request=request, enforce=True,
            )  # fmt: skip
            order = SalesOrder(
                organization_id=data.branch.organization_id,
                number=next_number(data.branch.organization_id, "SO"),
                created_by=user,
                **_header_values(data),
            )
            order.save()
            rows = [
                SalesOrderLine(order=order, line_no=i + 1, **_line_values(p))
                for i, p in enumerate(priced)
            ]
            SalesOrderLine.objects.bulk_create(rows)
            _set_totals(order, rows)
            order.save()
            _audit("sales_order.created", order, user, request, total=str(order.total))
    except SaleError as exc:
        raise OrderError(str(exc.detail), exc.get_codes()) from exc  # type: ignore[arg-type]
    return order


def _lock_order(order: SalesOrder) -> SalesOrder:
    return (
        SalesOrder.objects.select_for_update()
        .select_related("branch", "warehouse")
        .get(pk=order.pk)
    )


def _reserve(order: SalesOrder, user: Any) -> None:
    lines = list(order.lines.select_related("variant__product"))
    # allocate_stock only reads ``input.variant`` and ``quote.base_quantity``.
    wanted = [
        SimpleNamespace(
            input=SimpleNamespace(variant=ln.variant, serials=[]),
            quote=SimpleNamespace(base_quantity=ln.base_quantity),
        )
        for ln in lines
    ]
    allocations = allocate_stock(order.warehouse, cast(Sequence[PricedLine], wanted))
    lots = {
        lot.pk: lot
        for lot in Lot.objects.filter(
            pk__in=[a.lot_id for picks in allocations for a in picks if a.lot_id]
        )
    }
    for line, picks in zip(lines, allocations, strict=True):
        held = []
        for a in picks:
            reservation = reserve(
                location=a.location, variant=line.variant, quantity=a.quantity,
                lot=lots.get(a.lot_id), reference=order.number, user=user, note="Sales order",
            )  # fmt: skip
            held.append({
                "reservation": str(reservation.pk), "location": str(a.location.pk),
                "location_code": a.location.code, "lot": str(a.lot_id) if a.lot_id else None,
                "lot_number": a.lot_number, "quantity": str(a.quantity),
            })  # fmt: skip
        line.allocations = held
        line.save(update_fields=["allocations", "updated_at"])


def confirm_order(
    order: SalesOrder, *, user: Any, override_reason: str = "", request: Any = None
) -> SalesOrder:
    """Check the customer's credit (under the customer row lock) and reserve the stock."""
    try:
        return _confirm(order, user=user, override_reason=override_reason, request=request)
    except credit.CreditOverrideDenied as exc:
        credit.audit_refusal(exc, user=user, request=request)
        raise


def _confirm(order: SalesOrder, *, user: Any, override_reason: str, request: Any) -> SalesOrder:
    with transaction.atomic():
        order = _lock_order(order)
        if order.status != OrderStatus.DRAFT:
            raise OrderConflict("Only a draft order can be confirmed.", "invalid_status")
        if not has_permission(user, "sales.create", branch=order.branch):
            raise PermissionDenied("You cannot sell for this branch.")
        customer = credit.lock_customer(order.customer_id)
        if not customer.is_active:
            raise OrderError("This customer is archived.", "customer_inactive")
        override = credit.check_credit(
            customer, order.total, branch=order.branch, user=user,
            override_reason=override_reason, request=request, document=order.number,
        )  # fmt: skip
        _reserve(order, user)
        order.status = OrderStatus.CONFIRMED
        order.confirmed_at, order.confirmed_by = timezone.now(), user
        order.credit_override = override
        order.save()
        _audit("sales_order.confirmed", order, user, request, total=str(order.total),
               credit_override=bool(override))  # fmt: skip
    return order


def _active_reservations(line: SalesOrderLine) -> list[StockReservation]:
    ids = [uuid.UUID(str(a["reservation"])) for a in line.allocations]
    found = {
        r.pk: r
        for r in StockReservation.objects.select_for_update(of=("self",))
        .filter(pk__in=ids, status=ReservationStatus.ACTIVE)
        .select_related("location", "variant", "lot")
    }
    return [found[pk] for pk in ids if pk in found]


def _consume(
    line: SalesOrderLine, base: Decimal, *, user: Any, reference: str
) -> list[MovementLine]:
    """Use ``base`` units of the line's reservations, oldest first. A reservation used
    in part is consumed and its remainder reserved again at the same place."""
    remaining = base
    movements: list[MovementLine] = []
    allocations = list(line.allocations)
    for reservation in _active_reservations(line):
        if remaining <= 0:
            break
        take = min(reservation.quantity, remaining)
        release(reservation, user=user, consumed=True)
        if take < reservation.quantity:
            rest = reserve(
                location=reservation.location, variant=reservation.variant,
                quantity=reservation.quantity - take, lot=reservation.lot,
                reference=line.order.number, user=user, note="Sales order, remainder",
            )  # fmt: skip
            allocations.append({
                "reservation": str(rest.pk), "location": str(rest.location_id),
                "location_code": rest.location.code,
                "lot": str(rest.lot_id) if rest.lot_id else None,
                "lot_number": rest.lot.lot_number if rest.lot else None,
                "quantity": str(rest.quantity),
            })  # fmt: skip
        movements.append(MovementLine(
            reservation.location, reservation.variant, -take, MovementType.SALES_ISSUE,
            Bucket.ON_HAND, reservation.lot, note=reference,
        ))  # fmt: skip
        remaining -= take
    if remaining > 0:
        raise OrderConflict("The stock reserved for this order does not cover it.", "not_reserved")
    line.allocations = allocations
    return movements


def invoice_order(
    order: SalesOrder,
    *,
    user: Any,
    lines: Sequence[InvoiceLineInput] | None = None,
    date: datetime.date | None = None,
    note: str = "",
    request: Any = None,
) -> SalesInvoice:
    """Hand goods over on account: issue the reserved stock and invoice it. Without
    ``lines``, everything not yet invoiced. The invoice is due after the order's terms."""
    with transaction.atomic():
        order = _lock_order(order)
        if order.status not in (OrderStatus.CONFIRMED, OrderStatus.PARTLY_INVOICED):
            raise OrderConflict("Only a confirmed order can be invoiced.", "invalid_status")
        if not has_permission(user, "orders.fulfil", branch=order.branch):
            raise PermissionDenied("You cannot hand over orders for this branch.")
        order_lines = {
            ln.pk: ln for ln in SalesOrderLine.objects.select_for_update().filter(order=order)
        }
        if lines is None:
            wanted = [
                (ln, ln.quantity - ln.invoiced_quantity)
                for ln in sorted(order_lines.values(), key=lambda x: x.line_no)
                if ln.quantity > ln.invoiced_quantity
            ]
        else:
            wanted = []
            for item in lines:
                ln = order_lines.get(item.order_line.pk)
                if ln is None:
                    raise OrderError("That line is not on this order.", "invalid_line")
                if item.quantity <= 0:
                    continue
                if item.quantity > ln.quantity - ln.invoiced_quantity:
                    raise OrderConflict(
                        f"Line {ln.line_no}: only "
                        f"{(ln.quantity - ln.invoiced_quantity).normalize():f} is left to invoice.",
                        "over_invoiced",
                    )
                wanted.append((ln, item.quantity))
        if not wanted:
            raise OrderError("Choose something to invoice.", "nothing_to_invoice")
        day = date or business_today()
        if day > business_today():
            raise OrderError("An invoice cannot be dated in the future.", "future_date")
        number = next_number(order.organization_id, "CI")
        movements: list[MovementLine] = []
        rows: list[SalesInvoiceLine] = []
        for ln, quantity in wanted:
            done = SalesInvoiceLine.objects.filter(order_line=ln).aggregate(
                base=Sum("base_quantity"), listed=Sum("resolved_amount")
            )
            final = quantity == ln.quantity - ln.invoiced_quantity
            if final:
                # The last part takes what is left, so rounding never leaves a remainder.
                base = ln.base_quantity - (done["base"] or ZERO)
                amount = ln.line_total - ln.invoiced_amount
                listed = _list_amount(ln.resolved_unit_price, ln.quantity, ln.line_total) - (
                    done["listed"] or ZERO
                )
            else:
                base = q_quantity(quantity * ln.factor)
                amount = q_money(ln.unit_price * quantity)
                listed = max(q_money(ln.resolved_unit_price * quantity), amount)
            ln.order = order
            movements += _consume(ln, base, user=user, reference=number)
            ln.invoiced_quantity += quantity
            ln.invoiced_amount += amount
            ln.save(update_fields=["invoiced_quantity", "invoiced_amount", "allocations",
                                   "updated_at"])  # fmt: skip
            rows.append(SalesInvoiceLine(
                order_line=ln, quantity=quantity, base_quantity=base, unit_price=ln.unit_price,
                resolved_amount=listed, line_total=amount,
            ))  # fmt: skip
        subtotal = sum((r.resolved_amount for r in rows), ZERO)
        total = sum((r.line_total for r in rows), ZERO)
        if total <= 0:
            raise OrderError("An invoice must be for more than zero.", "zero_invoice")
        invoice = SalesInvoice.objects.create(
            organization_id=order.organization_id, branch_id=order.branch_id,
            warehouse_id=order.warehouse_id, order=order, customer_id=order.customer_id,
            number=number, date=day,
            due_date=day + datetime.timedelta(days=order.payment_terms_days),
            currency=order.currency, subtotal=subtotal, discount_total=subtotal - total,
            total=total, note=note.strip()[:300], created_by=user,
        )  # fmt: skip
        for r in rows:
            r.invoice = invoice
        SalesInvoiceLine.objects.bulk_create(rows)
        post_movements(
            movements, user=user, document=DocumentRef("sales_invoice", str(invoice.pk), number)
        )
        order.invoiced_total += total
        everything = all(ln.invoiced_quantity >= ln.quantity for ln in order_lines.values())
        order.status = OrderStatus.INVOICED if everything else OrderStatus.PARTLY_INVOICED
        order.save(update_fields=["invoiced_total", "status", "updated_at"])
        enqueue(order.organization_id, EventKind.SALES_INVOICE, invoice.pk, number=number)
        _audit("sales_invoice.created", invoice, user, request, order=order.number,
               total=str(total))  # fmt: skip
    return invoice


def cancel_order(order: SalesOrder, *, user: Any, reason: str, request: Any = None) -> SalesOrder:
    """Cancel an order nothing was invoiced from. Its reserved stock is released."""
    if not reason.strip():
        raise OrderError("Give a reason.", "reason_required")
    with transaction.atomic():
        order = _lock_order(order)
        if order.status not in (OrderStatus.DRAFT, OrderStatus.CONFIRMED):
            raise OrderConflict(
                "An order that was invoiced (or cancelled) cannot be cancelled.", "invalid_status"
            )
        if not has_permission(user, "sales.cancel", branch=order.branch):
            raise PermissionDenied("You cannot cancel orders for this branch.")
        for line in order.lines.all():
            for reservation in _active_reservations(line):
                release(reservation, user=user)
        order.status = OrderStatus.CANCELLED
        order.cancelled_at, order.cancelled_by = timezone.now(), user
        order.cancelled_reason = reason.strip()[:300]
        order.save()
        _audit("sales_order.cancelled", order, user, request, reason=order.cancelled_reason)
    return order


# --- Credit notes ------------------------------------------------------------------


@dataclass
class CreditLineInput:
    invoice_line: SalesInvoiceLine
    quantity: Decimal
    restock: bool = True


def create_credit_note(
    invoice: SalesInvoice,
    *,
    user: Any,
    reason: str,
    lines: Sequence[CreditLineInput],
    date: datetime.date | None = None,
    request: Any = None,
) -> SalesCreditNote:
    """Credit all or part of an invoice. Each line credits quantity × the invoice's
    unit price (the last credit of a line takes what is left, so nothing drifts).
    ``restock`` takes the goods back into quarantine at the cost they were issued at,
    out of sellable stock until inspected (``set_credit_disposition``); without it
    only the amount is credited (goods kept by the customer or scrapped)."""
    if not reason.strip():
        raise OrderError("Give a reason for the credit note.", "reason_required")
    if not lines:
        raise OrderError("Choose what is credited.", "nothing_to_credit")
    with transaction.atomic():
        invoice = (
            SalesInvoice.objects.select_for_update()
            .select_related("branch", "customer", "warehouse")
            .get(pk=invoice.pk)
        )
        if not has_permission(user, "sales.refund", branch=invoice.branch):
            raise PermissionDenied("You cannot issue credit notes for this branch.")
        day = date or business_today()
        if day > business_today() or day < invoice.date:
            raise OrderError(
                "A credit note is dated between the invoice date and today.", "invalid_date"
            )
        invoice_lines = {
            ln.pk: ln
            for ln in SalesInvoiceLine.objects.select_for_update(of=("self",))
            .filter(invoice=invoice)
            .select_related("order_line__variant__product")
        }
        number = next_number(invoice.organization_id, "CN")
        note = SalesCreditNote(
            organization_id=invoice.organization_id, branch_id=invoice.branch_id,
            invoice=invoice, customer_id=invoice.customer_id, number=number, date=day,
            reason=reason.strip()[:300], total=ZERO, created_by=user,
        )  # fmt: skip
        rows: list[SalesCreditNoteLine] = []
        movements: list[MovementLine] = []
        seen: set[Any] = set()
        for item in lines:
            ln = invoice_lines.get(item.invoice_line.pk)
            if ln is None or ln.pk in seen:
                raise OrderError("A credited line is not on this invoice.", "invalid_line")
            seen.add(ln.pk)
            left = ln.quantity - ln.credited_quantity
            if item.quantity <= 0 or q_quantity(item.quantity) != item.quantity:
                raise OrderError("Credit quantities must be above zero.", "invalid_quantity")
            if item.quantity > left:
                raise OrderConflict(
                    f"Line {ln.order_line.line_no}: only {left.normalize():f} is left to credit.",
                    "over_credited",
                )
            factor = ln.order_line.factor
            if item.quantity == left:
                amount = ln.line_total - ln.credited_amount
                base = ln.base_quantity - sum(
                    (c.base_quantity for c in ln.credit_lines.all()), ZERO
                )
            else:
                amount = q_money(ln.unit_price * item.quantity)
                base = q_quantity(item.quantity * factor)
            row = SalesCreditNoteLine(
                invoice_line=ln, quantity=item.quantity, base_quantity=base, amount=amount,
                restocked=item.restock, disposition=Disposition.PENDING if item.restock else "",
            )  # fmt: skip
            if item.restock:
                moves, placed = _return_to_stock(invoice, ln, base, number)
                movements += moves
                row.allocations = placed
            rows.append(row)
            ln.credited_quantity += item.quantity
            ln.credited_amount += amount
            ln.save(update_fields=["credited_quantity", "credited_amount", "updated_at"])
        note.total = sum((r.amount for r in rows), ZERO)
        if note.total <= 0:
            raise OrderError("A credit note must be for more than zero.", "zero_credit")
        note.save()
        for r in rows:
            r.credit_note = note
        SalesCreditNoteLine.objects.bulk_create(rows)
        if movements:
            post_movements(
                movements, user=user, document=DocumentRef("credit_note", str(note.pk), number)
            )
        invoice.credited_total += note.total
        invoice.save(update_fields=["credited_total", "updated_at"])
        enqueue(invoice.organization_id, EventKind.CREDIT_NOTE, note.pk, number=number)
        _audit("credit_note.created", note, user, request, invoice=invoice.number,
               total=str(note.total), reason=note.reason)  # fmt: skip
    return note


def _return_to_stock(
    invoice: SalesInvoice, line: SalesInvoiceLine, base: Decimal, reference: str
) -> tuple[list[MovementLine], list[dict[str, Any]]]:
    """Put ``base`` units back where the invoice issued them, newest issue first, at
    the cost they left with. Earlier credit notes' returns are skipped first."""
    from apps.inventory.models import StockMovement

    variant = line.order_line.variant
    issues = list(
        StockMovement.objects.filter(
            document_type="sales_invoice", document_id=str(invoice.pk), variant=variant,
            movement_type=MovementType.SALES_ISSUE,
        ).order_by("-id")
    )  # fmt: skip
    already = sum(
        (
            Decimal(p["quantity"])
            for c in line.credit_lines.filter(restocked=True)
            for p in c.allocations
        ),
        ZERO,
    )
    moves: list[MovementLine] = []
    placed: list[dict[str, Any]] = []
    remaining = base
    for issue in issues:
        if remaining <= 0:
            break
        issued = -issue.quantity
        used = min(already, issued)
        already -= used
        take = min(issued - used, remaining)
        if take <= 0:
            continue
        unit_cost = -issue.value / issued
        moves.append(MovementLine(
            StockLocation.objects.get(pk=issue.location_id), variant, take,
            MovementType.CUSTOMER_RETURN, Bucket.QUARANTINE, issue.lot,
            value=q_price(unit_cost * take), note=reference,
        ))  # fmt: skip
        placed.append({"location": str(issue.location_id),
                       "lot": str(issue.lot_id) if issue.lot_id else None,
                       "quantity": str(take)})  # fmt: skip
        remaining -= take
    if remaining > 0:
        raise OrderError("Could not match the returned goods to what was issued.", "invalid_line")
    return moves, placed


def set_credit_disposition(
    *, line: SalesCreditNoteLine, user: Any, disposition: str, request: Any = None
) -> SalesCreditNoteLine:
    """Inspection of goods a credit note took back: on the shelf again, or damaged."""
    from apps.inventory.services import move_between_buckets

    if disposition not in (Disposition.RESTOCKED, Disposition.DAMAGED):
        raise OrderError("Choose restock or damaged.", "invalid_disposition")
    with transaction.atomic():
        locked = (
            SalesCreditNoteLine.objects.select_for_update(of=("self",))
            .select_related("credit_note__invoice", "invoice_line__order_line__variant")
            .get(pk=line.pk)
        )
        if locked.disposition != Disposition.PENDING:
            raise OrderConflict("This line has already been inspected.", "already_inspected")
        restock = disposition == Disposition.RESTOCKED
        to_bucket = Bucket.ON_HAND if restock else Bucket.DAMAGED
        kind = MovementType.RELEASE if restock else MovementType.DAMAGE
        variant = locked.invoice_line.order_line.variant
        moves: list[MovementLine] = []
        for pick in locked.allocations:
            pair = move_between_buckets(
                location=StockLocation.objects.get(pk=pick["location"]), variant=variant,
                quantity=Decimal(pick["quantity"]), from_bucket=Bucket.QUARANTINE,
                to_bucket=to_bucket, movement_type=kind,
                lot=variant.lots.get(pk=pick["lot"]) if pick.get("lot") else None,
                note=locked.credit_note.number,
            )  # fmt: skip
            pair[1].mirror_of = len(moves)
            moves.extend(pair)
        note = locked.credit_note
        try:
            post_movements(
                moves, user=user, document=DocumentRef("credit_note", str(note.pk), note.number)
            )
        except StockError as exc:
            raise OrderError(str(exc.detail), "stock_error") from exc
        locked.disposition = disposition
        locked.disposition_by, locked.disposition_at = user, timezone.now()
        locked.save(update_fields=["disposition", "disposition_by", "disposition_at", "updated_at"])
        _audit("credit_note.inspected", note, user, request, line=str(locked.pk),
               disposition=disposition)  # fmt: skip
    return locked
