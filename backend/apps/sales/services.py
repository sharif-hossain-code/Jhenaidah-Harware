"""Sales workflows shared by every channel (POS now; online orders in Phase 5).

- ``quote`` prices a cart with the pricing engine and says which lines need a
  manager's approval. It changes nothing.
- ``checkout`` completes a sale in one transaction: prices are resolved again on
  the server, stock is issued exactly once, payments must add up to the total, and
  a repeated request with the same idempotency key returns the first sale.
- ``suspend`` parks a cart without stock, payment or invoice number.
- ``void_suspended`` cancels a parked cart.
- ``create_return`` takes goods back against a completed sale into quarantine and
  refunds at most what is still refundable. ``set_disposition`` releases them to
  sellable stock or marks them damaged.

See ADR-0008.
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import timedelta
from decimal import Decimal
from typing import Any

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import APIException

from apps.access.services import has_permission
from apps.accounting.models import EventKind
from apps.accounting.outbox import enqueue
from apps.catalog.models import ProductVariant, Tracking, UnitOfMeasure
from apps.core.decimals import q_money, q_price, q_quantity
from apps.customers.models import Customer, PriceType
from apps.inventory.models import Bucket, MovementType, SerialNumber, SerialStatus, StockBalance
from apps.inventory.services import (
    DocumentRef,
    InsufficientStock,
    MovementLine,
    StockError,
    clean_serials,
    move_between_buckets,
    post_movements,
)
from apps.organizations.models import StockLocation
from apps.organizations.numbering import next_number
from apps.pos.models import RegisterSession
from apps.pos.services import PosError, lock_open_session
from apps.pricing.services import PriceQuote, PricingError, resolve_price

from .models import (
    Disposition,
    PaymentMethod,
    Sale,
    SaleLine,
    SalePayment,
    SaleReturn,
    SaleReturnLine,
    SaleStatus,
)

ZERO = Decimal("0.00")
HUNDRED = Decimal(100)


class SaleError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "sale_error"
    default_detail = "This sale is not allowed."

    def __init__(self, detail: str, code: str | None = None) -> None:
        super().__init__(detail, code or self.default_code)


class SaleConflict(SaleError):
    status_code = status.HTTP_409_CONFLICT  # type: ignore[assignment]
    default_code = "sale_conflict"


# --- Inputs ------------------------------------------------------------------------


@dataclass
class LineInput:
    variant: ProductVariant
    quantity: Decimal
    unit: UnitOfMeasure | None = None
    discount_percent: Decimal | None = None
    unit_price: Decimal | None = None  # a manual price instead of a percentage
    serials: list[str] = field(default_factory=list)


@dataclass
class PaymentInput:
    method: str
    amount: Decimal
    tendered: Decimal | None = None
    reference: str = ""


@dataclass
class ReturnLineInput:
    sale_line: SaleLine
    quantity: Decimal
    serials: list[str] = field(default_factory=list)


# --- Pricing -----------------------------------------------------------------------


@dataclass
class PricedLine:
    input: LineInput
    quote: PriceQuote
    requested_unit_price: Decimal | None
    needs_approval: bool = False

    @property
    def discount_amount(self) -> Decimal:
        return q_money(self.quote.resolved_unit_price * self.quote.quantity) - self.quote.line_total


def _requested_price(line: LineInput, resolved: Decimal) -> Decimal | None:
    if line.unit_price is not None and line.discount_percent is not None:
        raise SaleError(
            "Give either a discount or a price for a line, not both.", "invalid_discount"
        )
    if line.discount_percent is not None:
        if not (0 <= line.discount_percent <= 100):
            raise SaleError("A discount must be between 0 and 100%.", "invalid_discount")
        if line.discount_percent == 0:
            return None
        return q_price(resolved * (HUNDRED - line.discount_percent) / HUNDRED)
    if line.unit_price is not None:
        if line.unit_price < 0:
            raise SaleError("A price cannot be negative.", "invalid_discount")
        return q_price(line.unit_price)
    return None


def _price(
    line: LineInput, *, branch: Any, customer: Customer | None, user: Any, request: Any, check: bool
) -> PricedLine:
    """Resolve one line. ``check`` enforces override permissions (and audits refusals);
    otherwise lines that would need approval are only flagged."""
    try:
        base = resolve_price(
            line.variant, quantity=line.quantity, unit=line.unit, branch=branch, customer=customer
        )
        requested = _requested_price(line, base.resolved_unit_price)
        if requested is None or requested == base.resolved_unit_price:
            return PricedLine(line, base, None)
        if check:
            quote = resolve_price(
                line.variant,
                quantity=line.quantity,
                unit=line.unit,
                branch=branch,
                customer=customer,
                requested_unit_price=requested,
                user=user,
                request=request,
            )
            return PricedLine(line, quote, requested)
        allowed = has_permission(user, "sales.discount", branch=branch) and (
            base.minimum_unit_price is None
            or requested >= base.minimum_unit_price
            or has_permission(user, "pricing.override_minimum", branch=branch)
        )
        if allowed:
            quote = resolve_price(
                line.variant,
                quantity=line.quantity,
                unit=line.unit,
                branch=branch,
                customer=customer,
                requested_unit_price=requested,
                user=user,
                request=request,
            )
        else:
            # A preview only: checkout enforces the permission (and audits a refusal).
            quote = replace(
                base,
                unit_price=requested,
                overridden=True,
                line_total=q_money(requested * base.quantity),
            )
        return PricedLine(line, quote, requested, needs_approval=not allowed)
    except PricingError as exc:
        raise SaleError(str(exc), "pricing_error") from exc


@dataclass
class Totals:
    subtotal: Decimal
    discount_total: Decimal
    total: Decimal


def _totals(lines: Sequence[PricedLine]) -> Totals:
    subtotal = sum((q_money(p.quote.resolved_unit_price * p.quote.quantity) for p in lines), ZERO)
    total = sum((p.quote.line_total for p in lines), ZERO)
    return Totals(subtotal=subtotal, discount_total=subtotal - total, total=total)


def _check_lines(lines: Sequence[LineInput], organization_id: Any) -> None:
    if not lines:
        raise SaleError("Add at least one item.", "empty_sale")
    if len(lines) > 200:
        raise SaleError("A sale can have at most 200 lines.", "too_many_lines")
    for line in lines:
        if line.variant.organization_id != organization_id:
            raise SaleError("Item not found.", "not_found")
        if line.quantity <= 0:
            raise SaleError(
                f"Enter a quantity above zero for {line.variant.sku}.", "invalid_quantity"
            )


def quote(
    *, branch: Any, customer: Customer | None, lines: Sequence[LineInput], user: Any
) -> tuple[list[PricedLine], Totals]:
    _check_lines(lines, branch.organization_id)
    priced = [
        _price(ln, branch=branch, customer=customer, user=user, request=None, check=False)
        for ln in lines
    ]
    return priced, _totals(priced)


def price_lines(
    *,
    branch: Any,
    customer: Customer | None,
    lines: Sequence[LineInput],
    user: Any,
    request: Any = None,
    enforce: bool,
) -> tuple[list[PricedLine], Totals]:
    """Price lines with the till's rules, for other documents (quotations, sales
    orders). ``enforce`` refuses (and audits) prices the user may not give; otherwise
    such lines are only flagged ``needs_approval``."""
    _check_lines(lines, branch.organization_id)
    priced = [
        _price(ln, branch=branch, customer=customer, user=user, request=request, check=enforce)
        for ln in lines
    ]
    return priced, _totals(priced)


# --- Stock allocation --------------------------------------------------------------


@dataclass
class Allocation:
    location: StockLocation
    lot_id: Any
    lot_number: str
    quantity: Decimal  # base units
    serials: list[str] = field(default_factory=list)


def _allocate(warehouse: Any, priced: Sequence[PricedLine]) -> list[list[Allocation]]:
    """Pick where each line's stock comes from. Runs after the balances are locked.

    Untracked items: the warehouse's MAIN location first, then other locations.
    Lot items: earliest expiry first. Serial items: wherever each serial is.
    """
    variant_ids = {p.input.variant.pk for p in priced}
    balances = list(
        StockBalance.objects.select_for_update(of=("self",))
        .filter(warehouse=warehouse, variant_id__in=variant_ids)
        .select_related("location", "lot")
        .order_by("id")
    )
    free: dict[Any, Decimal] = {b.pk: b.available for b in balances}
    by_variant: dict[Any, list[StockBalance]] = defaultdict(list)
    for b in balances:
        by_variant[b.variant_id].append(b)

    def order(b: StockBalance) -> tuple[Any, ...]:
        expiry = b.lot.expiry_date.isoformat() if b.lot and b.lot.expiry_date else "9999"
        return (
            expiry,
            b.lot.lot_number if b.lot else "",
            b.location.code.upper() != "MAIN",
            b.location.code,
        )

    result: list[list[Allocation]] = []
    for p in priced:
        variant = p.input.variant
        need = p.quote.base_quantity
        if variant.product.tracking == Tracking.SERIAL:
            result.append(_allocate_serials(warehouse, p, free, by_variant[variant.pk]))
            continue
        picks: list[Allocation] = []
        for b in sorted(by_variant[variant.pk], key=order):
            if need <= 0:
                break
            take = min(free[b.pk], need)
            if take <= 0:
                continue
            free[b.pk] -= take
            need -= take
            picks.append(Allocation(b.location, b.lot_id, b.lot.lot_number if b.lot else "", take))
        if need > 0:
            have = p.quote.base_quantity - need
            raise InsufficientStock(
                f"Only {have.normalize():f} {variant.product.base_unit.code} of {variant.sku} "
                f"is available in {warehouse.code}."
            )
        result.append(picks)
    return result


def allocate_stock(warehouse: Any, priced: Sequence[PricedLine]) -> list[list[Allocation]]:
    """The POS allocation rules, shared with online orders. Call inside a transaction."""
    return _allocate(warehouse, priced)


def _allocate_serials(
    warehouse: Any, p: PricedLine, free: dict[Any, Decimal], balances: list[StockBalance]
) -> list[Allocation]:
    variant = p.input.variant
    serials = clean_serials(p.input.serials)
    if Decimal(len(serials)) != p.quote.base_quantity:
        raise SaleError(
            f"Scan {p.quote.base_quantity.normalize():f} serial number(s) for {variant.sku}.",
            "serials_required",
        )
    found = {
        s.serial.upper(): s
        for s in SerialNumber.objects.filter(
            variant=variant, status=SerialStatus.IN_STOCK, location__warehouse=warehouse
        ).filter(serial__in=serials)
    }
    missing = [s for s in serials if s not in found]
    if missing:
        raise SaleError(f"Not in stock here: {', '.join(missing)}.", "serial_not_in_stock")
    by_location: dict[Any, list[str]] = defaultdict(list)
    for s in serials:
        by_location[found[s].location_id].append(s)
    picks = []
    for location_id, items in by_location.items():
        balance = next((b for b in balances if b.location_id == location_id), None)
        qty = Decimal(len(items))
        if balance is None or free[balance.pk] < qty:
            raise InsufficientStock(
                f"{variant.sku}: the scanned serials are reserved or not available."
            )
        free[balance.pk] -= qty
        picks.append(Allocation(balance.location, None, "", qty, items))
    return picks


# --- Checkout ----------------------------------------------------------------------


def request_hash(payload: Any) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


def _check_key(key: str) -> str:
    key = (key or "").strip()
    if not (8 <= len(key) <= 64):
        raise SaleError("Send an idempotency key of 8 to 64 characters.", "idempotency_key")
    return key


def _replay(model: Any, organization_id: Any, key: str, digest: str) -> Any:
    existing = model.objects.filter(organization_id=organization_id, idempotency_key=key).first()
    if existing is None:
        return None
    if existing.request_hash != digest:
        raise SaleConflict(
            "This idempotency key was already used for a different request.",
            "idempotency_key_reused",
        )
    return existing


def _check_payments(payments: Sequence[PaymentInput], total: Decimal) -> list[SalePayment]:
    out = []
    applied = ZERO
    if sum(1 for p in payments if p.method == PaymentMethod.ON_ACCOUNT) > 1:
        raise SaleError("Put the on-account part in one payment.", "invalid_payment")
    for p in payments:
        if p.method not in PaymentMethod.values:
            raise SaleError("Choose cash, card, bank transfer or account.", "invalid_payment")
        amount = q_money(p.amount)
        if amount <= 0 or amount != p.amount:
            raise SaleError(
                "Payment amounts must be above zero with at most 2 decimals.", "invalid_payment"
            )
        reference = p.reference.strip()
        if p.method == PaymentMethod.CASH:
            tendered = q_money(p.tendered) if p.tendered is not None else amount
            if tendered < amount:
                raise SaleError("Cash tendered is less than the amount.", "invalid_payment")
        elif p.method == PaymentMethod.ON_ACCOUNT:
            if p.tendered is not None and q_money(p.tendered) != amount:
                raise SaleError("Only cash can be over-tendered.", "invalid_payment")
            tendered = amount
        else:
            if p.tendered is not None and q_money(p.tendered) != amount:
                raise SaleError("Only cash can be over-tendered.", "invalid_payment")
            if not reference:
                label = (
                    "card approval code" if p.method == PaymentMethod.CARD else "transfer reference"
                )
                raise SaleError(f"Enter the {label}.", "reference_required")
            tendered = amount
        applied += amount
        out.append(
            SalePayment(
                method=p.method,
                amount=amount,
                tendered=tendered,
                change=tendered - amount,
                reference=reference,
            )
        )
    if applied != total:
        raise SaleError(
            f"Payments add up to {applied} but the total is {total}.", "payment_mismatch"
        )
    return out


def checkout(
    *,
    session: RegisterSession,
    user: Any,
    lines: Sequence[LineInput],
    payments: Sequence[PaymentInput],
    idempotency_key: str,
    customer: Customer | None = None,
    customer_name: str = "",
    customer_phone: str = "",
    expected_total: Decimal | None = None,
    suspended_sale: Sale | None = None,
    discount_approver: Any = None,
    credit_approver: Any = None,
    credit_override_reason: str = "",
    note: str = "",
    request: Any = None,
) -> tuple[Sale, bool]:
    """Complete a sale. Returns ``(sale, created)``; ``created`` is False for a replay.

    An ``on_account`` payment charges the customer's credit account: the customer is
    locked and their credit checked in the sale's transaction (ADR-0012). Going over
    needs ``credit_override_reason`` and ``customers.credit_override`` held by the
    cashier or by ``credit_approver`` (a manager's approval at the till)."""
    org_id = session.organization_id
    key = _check_key(idempotency_key)
    digest = request_hash(
        {
            "session": session.pk,
            "customer": customer.pk if customer else None,
            "lines": [
                (
                    ln.variant.pk,
                    ln.unit.pk if ln.unit else None,
                    ln.quantity,
                    ln.discount_percent,
                    ln.unit_price,
                    sorted(ln.serials),
                )
                for ln in lines
            ],
            "payments": [(p.method, p.amount, p.tendered, p.reference) for p in payments],
            "suspended": suspended_sale.pk if suspended_sale else None,
        }
    )
    existing = _replay(Sale, org_id, key, digest)
    if existing is not None:
        return existing, False
    _check_lines(lines, org_id)
    if customer is not None and (customer.organization_id != org_id or not customer.is_active):
        raise SaleError("This customer cannot buy.", "invalid_customer")
    if session.opened_by_id != user.pk:
        raise PosError(
            "Only the cashier who opened this register can sell on it.", "not_your_session"
        )
    # Prices are resolved before the transaction, so a refused override stays audited.
    branch = session.branch
    price_user = discount_approver or user
    priced = [
        _price(ln, branch=branch, customer=customer, user=price_user, request=request, check=True)
        for ln in lines
    ]
    totals = _totals(priced)
    if expected_total is not None and q_money(expected_total) != totals.total:
        raise SaleConflict(
            f"Prices have changed: the total is now {totals.total}.", "price_changed"
        )
    payment_rows = _check_payments(payments, totals.total)
    on_account = sum((p.amount for p in payment_rows if p.method == PaymentMethod.ON_ACCOUNT), ZERO)
    if on_account and customer is None:
        raise SaleError("Choose the customer whose account is charged.", "customer_required")
    from apps.orders.credit import CreditOverrideDenied, audit_refusal

    try:
        with transaction.atomic():
            locked = lock_open_session(session)
            due_date = None
            if on_account and customer is not None:
                _charge_account(
                    customer, on_account, branch=branch, user=credit_approver or user,
                    override_reason=credit_override_reason, request=request,
                )  # fmt: skip
                from apps.accounting.posting import business_today

                due_date = business_today() + timedelta(days=customer.payment_terms_days)
            warehouse = locked.register.warehouse
            sale = _sale_row(locked, user, suspended_sale)
            sale.number = next_number(org_id, f"INV-{branch.code.upper()}")
            sale.status = SaleStatus.COMPLETED
            sale.customer = customer
            sale.customer_name = (customer.name if customer else customer_name.strip())[:200]
            sale.customer_phone = (
                customer.phone if customer and customer.phone else customer_phone.strip()
            )[:30]
            sale.price_type = customer.effective_price_type if customer else PriceType.RETAIL
            sale.currency = priced[0].quote.currency
            sale.subtotal, sale.discount_total, sale.total = (
                totals.subtotal,
                totals.discount_total,
                totals.total,
            )
            sale.paid_total = totals.total
            sale.change_given = sum((p.change for p in payment_rows), ZERO)
            sale.idempotency_key, sale.request_hash = key, digest
            sale.note = note.strip()[:300]
            sale.due_date = due_date
            sale.completed_at, sale.completed_by = timezone.now(), user
            if any(p.requested_unit_price is not None for p in priced) and discount_approver:
                sale.discount_approved_by = discount_approver
            sale.save()
            _issue_stock(sale, warehouse, priced, user)
            for row in payment_rows:
                row.sale = sale
                row.save()
            enqueue(org_id, EventKind.POS_SALE, sale.pk, number=sale.number)
    except CreditOverrideDenied as exc:
        audit_refusal(exc, user=credit_approver or user, request=request)
        raise
    except IntegrityError:
        # A duplicate request committed first (same idempotency key).
        existing = _replay(Sale, org_id, key, digest)
        if existing is None:
            raise
        return existing, False
    return sale, True


def _charge_account(
    customer: Customer,
    amount: Decimal,
    *,
    branch: Any,
    user: Any,
    override_reason: str,
    request: Any,
) -> None:
    """Lock the customer and check that ``amount`` more fits their credit."""
    from apps.orders.credit import check_credit, lock_customer

    locked = lock_customer(customer.pk)
    check_credit(
        locked, amount, branch=branch, user=user, override_reason=override_reason,
        request=request, document="till sale",
    )  # fmt: skip


def _sale_row(session: RegisterSession, user: Any, suspended: Sale | None) -> Sale:
    if suspended is None:
        return Sale(
            organization_id=session.organization_id,
            branch=session.branch,
            warehouse=session.register.warehouse,
            session=session,
            created_by=user,
        )
    sale = Sale.objects.select_for_update().get(pk=suspended.pk)
    if sale.status != SaleStatus.SUSPENDED:
        raise SaleConflict("This sale is no longer suspended.", "not_suspended")
    if sale.branch_id != session.branch_id:
        raise SaleError("Resume this sale in its own branch.", "wrong_branch")
    sale.lines.all().delete()  # parked lines are replaced by the checked-out cart
    sale.session = session
    sale.warehouse = session.register.warehouse
    return sale


def _issue_stock(sale: Sale, warehouse: Any, priced: Sequence[PricedLine], user: Any) -> None:
    allocations = _allocate(warehouse, priced)
    movement_lines: list[MovementLine] = []
    owners: list[int] = []
    rows = []
    for index, (p, picks) in enumerate(zip(priced, allocations, strict=True)):
        q = p.quote
        rows.append(
            SaleLine(
                sale=sale,
                line_no=index + 1,
                variant=p.input.variant,
                unit_id=q.unit_id,
                quantity=q.quantity,
                factor=q.factor,
                base_quantity=q.base_quantity,
                resolved_unit_price=q.resolved_unit_price,
                unit_price=q.unit_price,
                discount_amount=p.discount_amount,
                line_total=q.line_total,
                price_snapshot=q.as_snapshot(),
                serials=[s for a in picks for s in a.serials],
            )
        )
        for a in picks:
            lot = a.lot_id and p.input.variant.lots.get(pk=a.lot_id)
            movement_lines.append(
                MovementLine(
                    a.location,
                    p.input.variant,
                    -a.quantity,
                    MovementType.SALES_ISSUE,
                    lot=lot or None,
                    serials=a.serials,
                    note=sale.number,
                )
            )
            owners.append(index)
    movements = post_movements(
        movement_lines, user=user, document=DocumentRef("sale", str(sale.pk), sale.number)
    )
    for index, row in enumerate(rows):
        mine = [
            (m, a)
            for m, o, a in zip(movements, owners, _flat(allocations), strict=True)
            if o == index
        ]
        row.allocations = [
            {
                "location": str(a.location.pk),
                "location_code": a.location.code,
                "lot": str(a.lot_id) if a.lot_id else None,
                "lot_number": a.lot_number,
                "quantity": str(a.quantity),
                "value": str(-m.value),
                "serials": a.serials,
            }
            for m, a in mine
        ]
        row.cost_value = sum((-m.value for m, _ in mine), Decimal(0))
    SaleLine.objects.bulk_create(rows)


def _flat(allocations: list[list[Allocation]]) -> list[Allocation]:
    return [a for picks in allocations for a in picks]


# --- Suspended sales ---------------------------------------------------------------


def suspend(
    *,
    session: RegisterSession,
    user: Any,
    lines: Sequence[LineInput],
    customer: Customer | None = None,
    customer_name: str = "",
    note: str = "",
) -> Sale:
    """Park a cart. Prices are shown as they are now and resolved again at checkout;
    discounts are entered again when the sale is resumed. No stock is held."""
    _check_lines(lines, session.organization_id)
    with transaction.atomic():
        locked = lock_open_session(session)
        if locked.opened_by_id != user.pk:
            raise PosError(
                "Only the cashier who opened this register can use it.", "not_your_session"
            )
        plain = [LineInput(ln.variant, ln.quantity, ln.unit, serials=ln.serials) for ln in lines]
        priced = [
            _price(
                ln, branch=locked.branch, customer=customer, user=user, request=None, check=False
            )
            for ln in plain
        ]
        totals = _totals(priced)
        sale = Sale.objects.create(
            organization_id=locked.organization_id,
            branch=locked.branch,
            warehouse=locked.register.warehouse,
            session=locked,
            status=SaleStatus.SUSPENDED,
            customer=customer,
            customer_name=(customer.name if customer else customer_name)[:200],
            price_type=customer.effective_price_type if customer else PriceType.RETAIL,
            currency=priced[0].quote.currency,
            subtotal=totals.subtotal,
            discount_total=totals.discount_total,
            total=totals.total,
            note=note.strip()[:300],
            created_by=user,
        )
        SaleLine.objects.bulk_create(
            [
                SaleLine(
                    sale=sale,
                    line_no=i + 1,
                    variant=p.input.variant,
                    unit_id=p.quote.unit_id,
                    quantity=p.quote.quantity,
                    factor=p.quote.factor,
                    base_quantity=p.quote.base_quantity,
                    resolved_unit_price=p.quote.resolved_unit_price,
                    unit_price=p.quote.unit_price,
                    line_total=p.quote.line_total,
                    price_snapshot=p.quote.as_snapshot(),
                    serials=p.input.serials,
                )
                for i, p in enumerate(priced)
            ]
        )
    return sale


def void_suspended(*, sale: Sale, user: Any, reason: str) -> Sale:
    if not reason.strip():
        raise SaleError("Give a reason for voiding.", "reason_required")
    with transaction.atomic():
        locked = Sale.objects.select_for_update().get(pk=sale.pk)
        if locked.status != SaleStatus.SUSPENDED:
            raise SaleConflict(
                "Only a suspended sale can be voided. Use a return for a completed sale.",
                "not_suspended",
            )
        locked.status = SaleStatus.VOIDED
        locked.voided_at, locked.voided_by = timezone.now(), user
        locked.void_reason = reason.strip()[:200]
        locked.save()
    return locked


# --- Returns and refunds -----------------------------------------------------------


def refundable(sale: Sale) -> Decimal:
    return sale.total - sale.refunded_total


def create_return(
    *,
    session: RegisterSession,
    sale: Sale,
    user: Any,
    approver: Any,
    lines: Sequence[ReturnLineInput],
    reason: str,
    refund_method: str,
    refund_reference: str = "",
    idempotency_key: str,
) -> tuple[SaleReturn, bool]:
    """Take goods back into quarantine and refund them. ``(return, created)``."""
    org_id = session.organization_id
    key = _check_key(idempotency_key)
    digest = request_hash(
        {
            "sale": sale.pk,
            "lines": [(ln.sale_line.pk, ln.quantity, sorted(ln.serials)) for ln in lines],
            "method": refund_method,
            "reference": refund_reference,
            "reason": reason,
        }
    )
    existing = _replay(SaleReturn, org_id, key, digest)
    if existing is not None:
        return existing, False
    if not lines:
        raise SaleError("Choose what is being returned.", "empty_return")
    if not reason.strip():
        raise SaleError("Give a reason for the return.", "reason_required")
    if refund_method not in PaymentMethod.values:
        raise SaleError("Choose cash, card or bank transfer for the refund.", "invalid_payment")
    if refund_method not in (PaymentMethod.CASH, PaymentMethod.ON_ACCOUNT) and (
        not refund_reference.strip()
    ):
        raise SaleError(
            "Enter the card or transfer reference for the refund.", "reference_required"
        )
    try:
        with transaction.atomic():
            locked_session = lock_open_session(session)
            if locked_session.opened_by_id != user.pk:
                raise PosError(
                    "Only the cashier who opened this register can use it.", "not_your_session"
                )
            locked = Sale.objects.select_for_update().get(pk=sale.pk)
            if locked.status != SaleStatus.COMPLETED:
                raise SaleError("Only completed sales can be returned.", "not_completed")
            if locked.branch_id != locked_session.branch_id:
                raise SaleError("Return goods at the branch that sold them.", "wrong_branch")
            sale_lines = {
                ln.pk: ln
                for ln in SaleLine.objects.select_for_update(of=("self",))
                .filter(sale=locked)
                .select_related("variant__product")
            }
            ret = SaleReturn(
                organization_id=org_id,
                number=next_number(org_id, f"RET-{locked.branch.code.upper()}"),
                sale=locked,
                branch_id=locked.branch_id,
                warehouse_id=locked.warehouse_id,
                session=locked_session,
                reason=reason.strip()[:200],
                refund_method=refund_method,
                refund_reference=refund_reference.strip()[:60],
                refund_total=ZERO,
                idempotency_key=key,
                request_hash=digest,
                created_by=user,
                approved_by=approver,
            )
            ret.save()
            seen: set[Any] = set()
            movement_lines: list[MovementLine] = []
            return_rows = []
            for item in lines:
                line = sale_lines.get(item.sale_line.pk)
                if line is None or line.pk in seen:
                    raise SaleError("A returned line does not belong to this sale.", "invalid_line")
                seen.add(line.pk)
                row, moves = _return_line(ret, line, item)
                return_rows.append(row)
                movement_lines.extend(moves)
            ret.refund_total = sum((r.amount for r in return_rows), ZERO)
            if ret.refund_total > refundable(locked):
                raise SaleError(
                    "The refund is more than is left to refund on this sale.",
                    "refund_exceeds_balance",
                )
            if refund_method == PaymentMethod.ON_ACCOUNT:
                # Credit the account only as far as the sale charged it.
                charged = sum(
                    (p.amount for p in locked.payments.all()
                     if p.method == PaymentMethod.ON_ACCOUNT), ZERO,
                )  # fmt: skip
                credited = sum(
                    (r.refund_total for r in locked.returns.all()
                     if r.refund_method == PaymentMethod.ON_ACCOUNT), ZERO,
                )  # fmt: skip
                if locked.customer_id is None or ret.refund_total > charged - credited:
                    raise SaleError(
                        "Only the part of the sale charged to the account can go back to it.",
                        "not_on_account",
                    )
            if refund_method == PaymentMethod.CASH:
                from apps.pos.services import summarize

                if ret.refund_total > summarize(locked_session).expected_cash:
                    raise SaleError(
                        "There is not enough cash in the drawer for this refund.", "not_enough_cash"
                    )
            ret.save(update_fields=["refund_total"])
            locked.refunded_total += ret.refund_total
            locked.save(update_fields=["refunded_total", "updated_at"])
            post_movements(
                movement_lines,
                user=user,
                document=DocumentRef("sale_return", str(ret.pk), ret.number),
            )
            SaleReturnLine.objects.bulk_create(return_rows)
            enqueue(org_id, EventKind.SALE_RETURN, ret.pk, number=ret.number)
            for line in sale_lines.values():
                if line.pk in seen:
                    line.save(update_fields=["returned_quantity", "refunded_amount", "updated_at"])
    except IntegrityError:
        existing = _replay(SaleReturn, org_id, key, digest)
        if existing is None:
            raise
        return existing, False
    return ret, True


def _return_line(
    ret: SaleReturn, line: SaleLine, item: ReturnLineInput
) -> tuple[SaleReturnLine, list[MovementLine]]:
    qty = item.quantity
    left = line.quantity - line.returned_quantity
    if qty <= 0 or q_quantity(qty) != qty:
        raise SaleError("Return quantities must be above zero.", "invalid_quantity")
    if qty > left:
        raise SaleError(
            f"Only {left.normalize():f} of {line.variant.sku} can still be returned.", "over_return"
        )
    base = q_quantity(qty * line.factor)
    if base != qty * line.factor:
        raise SaleError("That quantity cannot be returned in this unit.", "invalid_quantity")
    # The last return of a line refunds whatever is left, so rounding never drifts.
    if qty == left:
        amount = line.line_total - line.refunded_amount
    else:
        amount = q_money(line.line_total * qty / line.quantity)
    tracking = line.variant.product.tracking
    serials = clean_serials(item.serials)
    if tracking == Tracking.SERIAL:
        returned = {s for r in line.return_lines.all() for s in r.serials}
        allowed = set(line.serials) - returned
        if Decimal(len(serials)) != base or not set(serials) <= allowed:
            raise SaleError(
                f"Choose {base.normalize():f} serial number(s) sold on this line.",
                "serials_required",
            )
    elif serials:
        raise SaleError(
            f"{line.variant.sku} is not tracked by serial number.", "serial_not_tracked"
        )
    # Put goods back where they came from, newest pick first, at the cost they left with.
    moves: list[MovementLine] = []
    placed: list[dict[str, Any]] = []
    remaining = base
    # Quantities that earlier returns already took back, newest pick first.
    already = sum((r.base_quantity for r in line.return_lines.all()), Decimal(0))
    for pick in reversed(line.allocations):
        if remaining <= 0:
            break
        pick_qty = Decimal(pick["quantity"])
        if tracking == Tracking.SERIAL:
            pick_serials = [s for s in serials if s in pick.get("serials", [])]
            take = Decimal(len(pick_serials))
        else:
            pick_serials = []
            used = min(already, pick_qty)
            already -= used
            take = min(pick_qty - used, remaining)
        if take <= 0:
            continue
        unit_cost = Decimal(pick["value"]) / pick_qty
        location = StockLocation.objects.get(pk=pick["location"])
        lot = line.variant.lots.get(pk=pick["lot"]) if pick.get("lot") else None
        moves.append(
            MovementLine(
                location,
                line.variant,
                take,
                MovementType.CUSTOMER_RETURN,
                Bucket.QUARANTINE,
                lot,
                value=q_price(unit_cost * take),
                serials=pick_serials,
                note=ret.number,
            )
        )
        placed.append({**pick, "quantity": str(take), "serials": pick_serials})
        remaining -= take
    if remaining > 0:
        raise SaleError("Could not match the returned quantity to the stock sold.", "invalid_line")
    line.returned_quantity += qty
    line.refunded_amount += amount
    row = SaleReturnLine(
        sale_return=ret,
        sale_line=line,
        quantity=qty,
        base_quantity=base,
        amount=amount,
        serials=serials,
        allocations=placed,
    )
    return row, moves


def set_disposition(*, line: SaleReturnLine, user: Any, disposition: str) -> SaleReturnLine:
    """Inspection result: back into sellable stock, or damaged."""
    if disposition not in (Disposition.RESTOCKED, Disposition.DAMAGED):
        raise SaleError("Choose restock or damaged.", "invalid_disposition")
    with transaction.atomic():
        locked = (
            SaleReturnLine.objects.select_for_update(of=("self",))
            .select_related("sale_return", "sale_line__variant__product")
            .get(pk=line.pk)
        )
        if locked.disposition != Disposition.PENDING:
            raise SaleConflict("This line has already been inspected.", "already_inspected")
        to_bucket = Bucket.ON_HAND if disposition == Disposition.RESTOCKED else Bucket.DAMAGED
        kind = MovementType.RELEASE if disposition == Disposition.RESTOCKED else MovementType.DAMAGE
        moves: list[MovementLine] = []
        for pick in locked.allocations:
            location = StockLocation.objects.get(pk=pick["location"])
            variant = locked.sale_line.variant
            lot = variant.lots.get(pk=pick["lot"]) if pick.get("lot") else None
            pair = move_between_buckets(
                location=location,
                variant=variant,
                quantity=Decimal(pick["quantity"]),
                from_bucket=Bucket.QUARANTINE,
                to_bucket=to_bucket,
                movement_type=kind,
                lot=lot,
                serials=pick.get("serials") or [],
                note=locked.sale_return.number,
            )
            pair[1].mirror_of = len(moves)
            moves.extend(pair)
        try:
            post_movements(
                moves,
                user=user,
                document=DocumentRef(
                    "sale_return", str(locked.sale_return_id), locked.sale_return.number
                ),
            )
        except StockError as exc:
            raise SaleError(str(exc.detail), "stock_error") from exc
        locked.disposition = disposition
        locked.disposition_by, locked.disposition_at = user, timezone.now()
        locked.save(update_fields=["disposition", "disposition_by", "disposition_at", "updated_at"])
    return locked


def suspended_for_branch(branch: Any) -> Any:
    return Sale.objects.filter(branch=branch, status=SaleStatus.SUSPENDED).filter(
        Q(session__isnull=True) | Q(session__branch=branch)
    )
