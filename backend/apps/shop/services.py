"""Online store workflows (ADR-0009).

- What the storefront shows: ``online_products``, ``availability`` and
  ``shelf_price`` (public retail prices only; a signed-in business customer sees
  their own prices in the cart).
- ``price_cart`` prices a cart with the pricing engine. The browser never sends
  prices.
- ``place_order`` re-prices the cart, checks the total the customer saw, and in one
  transaction numbers the order and reserves its stock with the same allocation
  rules and inventory services as the POS. A repeated request with the same
  idempotency key returns the first order.
- ``apply_payment`` confirms an order when its payment succeeds (called from the
  payment webhook). ``cancel_order`` and ``expire_unpaid_orders`` release the
  stock of unpaid orders. ``mark_ready`` and ``hand_over`` cover store pickup;
  handing over issues the reserved stock.
"""

from __future__ import annotations

import datetime
import secrets
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Q, QuerySet, Sum
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import APIException

from apps.accounting.models import EventKind
from apps.accounting.outbox import enqueue
from apps.audit.services import record_event
from apps.catalog.models import Product, ProductType, ProductVariant, Tracking, UnitOfMeasure
from apps.core.decimals import q_money
from apps.inventory.models import (
    Bucket,
    Lot,
    MovementType,
    ReorderRule,
    ReservationStatus,
    StockBalance,
    StockReservation,
)
from apps.inventory.services import (
    DocumentRef,
    InsufficientStock,
    MovementLine,
    post_movements,
    release,
    reserve,
)
from apps.organizations.models import Warehouse
from apps.organizations.numbering import next_number
from apps.pricing.services import PriceContext, PriceQuote, PricingError, resolve_price
from apps.sales.services import LineInput, PricedLine, allocate_stock, request_hash

from . import notifications
from .models import (
    Cart,
    FulfilmentMethod,
    FulfilmentStatus,
    NotificationKind,
    OnlineOrder,
    OnlineOrderLine,
    OrderPaymentStatus,
    OrderStatus,
    ShopAccount,
    StoreSettings,
)

ZERO = Decimal("0.00")
MAX_CART_LINES = 100


class ShopError(APIException):
    status_code: int = status.HTTP_400_BAD_REQUEST
    default_code = "shop_error"
    default_detail = "The request could not be completed."

    def __init__(self, detail: str, code: str | None = None) -> None:
        super().__init__(detail, code)


class ShopConflict(ShopError):
    status_code = status.HTTP_409_CONFLICT


class StoreClosed(ShopError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_code = "store_closed"


# --- The store -----------------------------------------------------------------------


def get_store() -> StoreSettings:
    """The organization the storefront sells for (``STOREFRONT_ORGANIZATION``)."""
    qs = StoreSettings.objects.select_related(
        "organization", "pricing_branch", "delivery_warehouse__branch"
    ).filter(organization__is_active=True)
    slug = settings.STOREFRONT_ORGANIZATION
    if slug:
        qs = qs.filter(organization__slug=slug)
    stores = list(qs[:2])
    if len(stores) != 1:
        raise StoreClosed("The online store is not set up.", "store_closed")
    return stores[0]


def pickup_points(store: StoreSettings) -> list[Warehouse]:
    return list(
        store.pickup_warehouses.filter(is_active=True, branch__is_active=True)
        .select_related("branch")
        .order_by("code")
    )


def fulfilment_warehouses(store: StoreSettings) -> list[Warehouse]:
    found = {w.pk: w for w in pickup_points(store)}
    if store.delivery_warehouse and store.delivery_warehouse.is_active:
        found[store.delivery_warehouse.pk] = store.delivery_warehouse
    return list(found.values())


def online_products(store: StoreSettings) -> QuerySet[Product]:
    """Products shown online: active, stocked, not serial-tracked, marked to sell online.

    Serial-tracked items need a serial chosen at handover, which online orders do not support yet.
    """
    return Product.objects.filter(
        organization_id=store.organization_id,
        is_active=True,
        sell_online=True,
        product_type=ProductType.STOCKED,
    ).exclude(tracking=Tracking.SERIAL)


def online_variants(store: StoreSettings) -> QuerySet[ProductVariant]:
    return ProductVariant.objects.filter(
        is_active=True, product__in=online_products(store)
    ).select_related("product__base_unit", "product__category", "product__brand")


def availability(variant_ids: Sequence[Any], warehouses: Sequence[Warehouse]) -> dict[Any, Decimal]:
    """Free stock (on hand minus reserved) per variant, in base units."""
    rows = (
        StockBalance.objects.filter(variant_id__in=variant_ids, warehouse__in=warehouses)
        .values("variant_id")
        .annotate(on_hand=Sum("on_hand"), reserved=Sum("reserved"))
    )
    return {r["variant_id"]: max(r["on_hand"] - r["reserved"], Decimal(0)) for r in rows}


def low_stock_levels(
    variant_ids: Sequence[Any], warehouses: Sequence[Warehouse]
) -> dict[Any, Decimal]:
    rows = (
        ReorderRule.objects.filter(variant_id__in=variant_ids, warehouse__in=warehouses)
        .values("variant_id")
        .annotate(minimum=Sum("min_quantity"))
    )
    return {r["variant_id"]: r["minimum"] for r in rows}


def stock_label(free: Decimal, minimum: Decimal | None) -> str:
    """What the public sees. Exact quantities stay internal (section 7.9)."""
    if free <= 0:
        return "out_of_stock"
    if minimum is not None and free <= minimum:
        return "low_stock"
    return "in_stock"


def shelf_price(
    store: StoreSettings,
    variant: ProductVariant,
    unit: UnitOfMeasure | None = None,
    context: PriceContext | None = None,
) -> PriceQuote | None:
    """The public retail price of one unit, or None when the item has no price."""
    try:
        return resolve_price(
            variant,
            quantity=Decimal(1),
            unit=unit,
            branch=store.pricing_branch,
            customer=None,
            context=context,
        )
    except PricingError:
        return None


def sellable_units(product: Product) -> list[UnitOfMeasure]:
    units = [product.base_unit]
    units += [
        c.unit
        for c in product.conversions.filter(is_active=True, can_sell=True)
        .select_related("unit")
        .order_by("factor")
    ]
    return units


# --- Cart ----------------------------------------------------------------------------


@dataclass
class CartLine:
    variant_id: str
    unit_id: str | None
    quantity: Decimal


def parse_cart_lines(raw: Any) -> list[CartLine]:
    """Check the shape of submitted cart lines and merge repeats of the same item."""
    if not isinstance(raw, list):
        raise ShopError("Send the cart as a list of lines.", "invalid_cart")
    merged: dict[tuple[str, str | None], CartLine] = {}
    for item in raw:
        if not isinstance(item, dict) or "variant" not in item:
            raise ShopError("Each cart line needs an item.", "invalid_cart")
        try:
            quantity = Decimal(str(item.get("quantity", "1")))
        except InvalidOperation as exc:
            raise ShopError("Enter a valid quantity.", "invalid_quantity") from exc
        if not quantity.is_finite() or quantity <= 0 or quantity > Decimal("100000"):
            raise ShopError("Enter a quantity above zero.", "invalid_quantity")
        if quantity.as_tuple().exponent < -4:  # type: ignore[operator]
            raise ShopError("Quantities can have at most 4 decimal places.", "invalid_quantity")
        variant_id = str(item["variant"])
        unit_id = str(item["unit"]) if item.get("unit") else None
        key = (variant_id, unit_id)
        if key in merged:
            merged[key].quantity += quantity
        else:
            merged[key] = CartLine(variant_id, unit_id, quantity)
    if len(merged) > MAX_CART_LINES:
        raise ShopError(f"A cart can hold at most {MAX_CART_LINES} items.", "too_many_lines")
    return list(merged.values())


def stored_lines(cart: Cart) -> list[CartLine]:
    try:
        return parse_cart_lines(cart.lines)
    except ShopError:
        return []


def save_cart(cart: Cart, lines: Sequence[CartLine]) -> None:
    cart.lines = [
        {"variant": ln.variant_id, "unit": ln.unit_id, "quantity": str(ln.quantity)} for ln in lines
    ]
    cart.save(update_fields=["lines", "updated_at"])


def merge_carts(target: Cart, source: Cart) -> None:
    """When a guest signs in, their guest cart is added to their account's cart."""
    lines = stored_lines(target) + stored_lines(source)
    save_cart(target, parse_cart_lines(_as_raw(lines)))
    source.lines = []
    source.save(update_fields=["lines", "updated_at"])


def _as_raw(lines: Sequence[CartLine]) -> list[dict[str, Any]]:
    return [
        {"variant": ln.variant_id, "unit": ln.unit_id, "quantity": str(ln.quantity)} for ln in lines
    ]


@dataclass
class PricedCartLine:
    line: CartLine
    variant: ProductVariant | None
    unit: UnitOfMeasure | None
    quote: PriceQuote | None
    stock: str = "out_of_stock"
    problem: str = ""  # unavailable, invalid_unit, no_price, insufficient_stock


@dataclass
class CartQuote:
    lines: list[PricedCartLine]
    subtotal: Decimal
    delivery_fee: Decimal
    currency: str
    problems: list[str] = field(default_factory=list)
    weight_kg: Decimal = Decimal(0)

    @property
    def ok(self) -> bool:
        return bool(self.lines) and not any(p.problem for p in self.lines)


def delivery_zones(store: StoreSettings) -> list[Any]:
    from apps.delivery.models import DeliveryZone

    return list(DeliveryZone.objects.filter(organization_id=store.organization_id, is_active=True))


def delivery_fee_for(
    store: StoreSettings, subtotal: Decimal, zone: Any = None, weight_kg: Decimal = ZERO
) -> Decimal:
    """The delivery charge. With a zone: its base fee (free from its threshold) plus
    its heavy-load fee above its weight limit. Without zones: the store's flat fee."""
    if zone is None:
        if store.free_delivery_over is not None and subtotal >= store.free_delivery_over:
            return ZERO
        return q_money(store.delivery_fee)
    fee = ZERO if zone.free_over is not None and subtotal >= zone.free_over else zone.base_fee
    if zone.heavy_over_kg is not None and weight_kg > zone.heavy_over_kg:
        fee += zone.heavy_fee
    return q_money(fee)


def price_cart(
    store: StoreSettings,
    lines: Sequence[CartLine],
    *,
    customer: Any = None,
    warehouses: Sequence[Warehouse] | None = None,
    zone: Any = None,
) -> CartQuote:
    """Price every line on the server and check stock in ``warehouses`` (default: any
    warehouse the store fulfils from)."""
    warehouses = list(warehouses) if warehouses is not None else fulfilment_warehouses(store)
    variants = {
        str(v.pk): v
        for v in online_variants(store).filter(
            pk__in=[_uuid_or_none(ln.variant_id) for ln in lines]
        )
    }
    unit_ids = [_uuid_or_none(ln.unit_id) for ln in lines if ln.unit_id]
    units = {
        str(u.pk): u
        for u in UnitOfMeasure.objects.filter(
            organization_id=store.organization_id, pk__in=unit_ids
        )
    }
    free = availability([v.pk for v in variants.values()], warehouses)
    minimums = low_stock_levels([v.pk for v in variants.values()], warehouses)
    needed: dict[Any, Decimal] = {}
    priced: list[PricedCartLine] = []
    for ln in lines:
        variant = variants.get(ln.variant_id)
        if variant is None:
            priced.append(PricedCartLine(ln, None, None, None, problem="unavailable"))
            continue
        unit = units.get(ln.unit_id) if ln.unit_id else variant.product.base_unit
        if unit is None:
            priced.append(PricedCartLine(ln, variant, None, None, problem="invalid_unit"))
            continue
        try:
            quote = resolve_price(
                variant,
                quantity=ln.quantity,
                unit=unit,
                branch=store.pricing_branch,
                customer=customer,
            )
        except PricingError:
            priced.append(PricedCartLine(ln, variant, unit, None, problem="no_price"))
            continue
        needed[variant.pk] = needed.get(variant.pk, Decimal(0)) + quote.base_quantity
        priced.append(PricedCartLine(ln, variant, unit, quote))
    for p in priced:
        if p.variant is None or p.quote is None:
            continue
        have = free.get(p.variant.pk, Decimal(0))
        p.stock = stock_label(have, minimums.get(p.variant.pk))
        if needed[p.variant.pk] > have:
            p.problem = "insufficient_stock"
    subtotal = sum((p.quote.line_total for p in priced if p.quote and not p.problem), ZERO)
    # Items without a recorded weight count as zero; staff see the known weight.
    weight = sum(
        (
            p.quote.base_quantity * (p.variant.weight_kg or ZERO)
            for p in priced
            if p.quote and p.variant and not p.problem
        ),
        ZERO,
    )
    return CartQuote(
        lines=priced,
        subtotal=subtotal,
        delivery_fee=delivery_fee_for(store, subtotal, zone, weight),
        currency=store.organization.currency,
        problems=sorted({p.problem for p in priced if p.problem}),
        weight_kg=weight.quantize(Decimal("0.001")),
    )


def _uuid_or_none(value: str | None) -> Any:
    import uuid

    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError):
        return None


# --- Placing an order ----------------------------------------------------------------


@dataclass
class CheckoutInput:
    fulfilment_method: str
    pickup_warehouse: Warehouse | None
    contact_name: str
    contact_email: str
    contact_phone: str
    delivery_address: dict[str, str]
    note: str
    language: str
    expected_total: Decimal
    idempotency_key: str
    delivery_zone: Any = None

    def digest(self, account: ShopAccount | None) -> str:
        return request_hash(
            {
                "account": str(account.pk) if account else None,
                "method": self.fulfilment_method,
                "pickup": str(self.pickup_warehouse.pk) if self.pickup_warehouse else None,
                "name": self.contact_name,
                "email": self.contact_email.lower(),
                "phone": self.contact_phone,
                "address": self.delivery_address,
                "zone": str(self.delivery_zone.pk) if self.delivery_zone else None,
                "note": self.note,
                "expected_total": str(self.expected_total),
            }
        )


def _check_key(key: str) -> str:
    key = (key or "").strip()
    if not (8 <= len(key) <= 64):
        raise ShopError("Send an idempotency key of 8 to 64 characters.", "idempotency_key")
    return key


def _replay(store: StoreSettings, key: str, digest: str) -> OnlineOrder | None:
    existing = OnlineOrder.objects.filter(
        organization_id=store.organization_id, idempotency_key=key
    ).first()
    if existing is None:
        return None
    if existing.request_hash != digest:
        raise ShopConflict(
            "This idempotency key was already used for a different order.",
            "idempotency_key_reused",
        )
    return existing


def place_order(
    *,
    store: StoreSettings,
    cart: Cart,
    account: ShopAccount | None,
    data: CheckoutInput,
    request: Any = None,
) -> tuple[OnlineOrder, bool]:
    """Create the order and reserve its stock. Returns ``(order, created)``."""
    key = _check_key(data.idempotency_key)
    digest = data.digest(account)
    existing = _replay(store, key, digest)
    if existing is not None:
        return existing, False
    if not store.is_open:
        raise StoreClosed("The online store is not taking orders right now.", "store_closed")
    if account is None and not store.allow_guest_checkout:
        raise ShopError("Sign in or create an account to order.", "sign_in_required")
    warehouse = _fulfilment_warehouse(store, data)
    customer = account.customer if account else None
    lines = stored_lines(cart)
    if not lines:
        raise ShopError("Your cart is empty.", "empty_cart")
    zone = data.delivery_zone if data.fulfilment_method == FulfilmentMethod.DELIVERY else None
    cart_quote = price_cart(store, lines, customer=customer, warehouses=[warehouse], zone=zone)
    if not cart_quote.ok:
        if "insufficient_stock" in cart_quote.problems:
            raise InsufficientStock(
                f"Some items are not available in the quantity you want at {warehouse.name}."
            )
        raise ShopError(
            "Some items in your cart can no longer be ordered. Check your cart.", "cart_problem"
        )
    subtotal = cart_quote.subtotal
    fee = ZERO if data.fulfilment_method == FulfilmentMethod.PICKUP else cart_quote.delivery_fee
    total = subtotal + fee
    if q_money(data.expected_total) != total:
        raise ShopConflict(
            f"Prices or delivery charges changed. The total is now {total} {cart_quote.currency}.",
            "price_changed",
        )
    priced = [
        PricedLine(
            LineInput(variant=p.variant, quantity=p.line.quantity, unit=p.unit), p.quote, None
        )
        for p in cart_quote.lines
        if p.variant is not None and p.quote is not None
    ]
    try:
        with transaction.atomic():
            order = _create_order(
                store, warehouse, account, data, key, digest, subtotal, fee, total, cart_quote
            )
            _reserve(order, warehouse, priced)
            cart.lines = []
            cart.save(update_fields=["lines", "updated_at"])
            record_event(
                "online_order.placed",
                actor_label=order.contact_email,
                organization_id=order.organization_id,
                branch_id=order.branch_id,
                entity=order,
                request=request,
                metadata={
                    "number": order.number,
                    "total": str(order.total),
                    "method": order.fulfilment_method,
                    "warehouse": warehouse.code,
                    "guest": account is None,
                },
            )
            notifications.queue(order, NotificationKind.PLACED)
    except IntegrityError:
        existing = _replay(store, key, digest)
        if existing is None:
            raise
        return existing, False
    return order, True


def _fulfilment_warehouse(store: StoreSettings, data: CheckoutInput) -> Warehouse:
    if data.fulfilment_method == FulfilmentMethod.DELIVERY:
        if store.delivery_warehouse is None or not store.delivery_warehouse.is_active:
            raise ShopError("Home delivery is not available.", "delivery_unavailable")
        if not (data.delivery_address.get("area") and data.delivery_address.get("street")):
            raise ShopError("Enter the delivery area and street.", "address_required")
        zones = delivery_zones(store)
        zone_ids = {z.pk for z in zones}
        if zones and (data.delivery_zone is None or data.delivery_zone.pk not in zone_ids):
            raise ShopError("Choose the delivery zone.", "zone_required")
        if not zones:
            data.delivery_zone = None
        return store.delivery_warehouse
    if data.fulfilment_method == FulfilmentMethod.PICKUP:
        points = {w.pk: w for w in pickup_points(store)}
        if data.pickup_warehouse is None or data.pickup_warehouse.pk not in points:
            raise ShopError("Choose a store to collect from.", "pickup_required")
        return points[data.pickup_warehouse.pk]
    raise ShopError("Choose delivery or pickup.", "fulfilment_required")


def _create_order(
    store: StoreSettings,
    warehouse: Warehouse,
    account: ShopAccount | None,
    data: CheckoutInput,
    key: str,
    digest: str,
    subtotal: Decimal,
    fee: Decimal,
    total: Decimal,
    cart_quote: CartQuote,
) -> OnlineOrder:
    customer = account.customer if account else None
    is_delivery = data.fulfilment_method == FulfilmentMethod.DELIVERY
    return OnlineOrder.objects.create(
        organization_id=store.organization_id,
        number=next_number(store.organization_id, "WEB"),
        account=account,
        customer=customer,
        branch_id=warehouse.branch_id or store.pricing_branch_id,
        warehouse=warehouse,
        pricing_branch=store.pricing_branch,
        status=OrderStatus.PENDING_PAYMENT,
        payment_status=OrderPaymentStatus.UNPAID,
        fulfilment_status=FulfilmentStatus.UNFULFILLED,
        fulfilment_method=data.fulfilment_method,
        contact_name=data.contact_name,
        contact_email=data.contact_email,
        contact_phone=data.contact_phone,
        delivery_address=data.delivery_address if is_delivery else {},
        delivery_zone=data.delivery_zone if is_delivery else None,
        weight_kg=cart_quote.weight_kg,
        note=data.note,
        language=data.language,
        price_type=customer.effective_price_type if customer else "retail",
        currency=cart_quote.currency,
        subtotal=subtotal,
        delivery_fee=fee,
        total=total,
        idempotency_key=key,
        request_hash=digest,
        access_token=secrets.token_urlsafe(32),
        expires_at=timezone.now() + datetime.timedelta(minutes=store.payment_timeout_minutes),
    )


def _reserve(order: OnlineOrder, warehouse: Warehouse, priced: Sequence[PricedLine]) -> None:
    allocations = allocate_stock(warehouse, priced)
    lots = {
        lot.pk: lot
        for lot in Lot.objects.filter(
            pk__in=[a.lot_id for picks in allocations for a in picks if a.lot_id]
        )
    }
    for index, (p, picks) in enumerate(zip(priced, allocations, strict=True)):
        q = p.quote
        held = []
        for a in picks:
            reservation = reserve(
                location=a.location,
                variant=p.input.variant,
                quantity=a.quantity,
                lot=lots.get(a.lot_id),
                reference=order.number,
                user=None,
                note="Online order",
            )
            held.append(
                {
                    "reservation": str(reservation.pk),
                    "location": str(a.location.pk),
                    "location_code": a.location.code,
                    "lot": str(a.lot_id) if a.lot_id else None,
                    "lot_number": a.lot_number,
                    "quantity": str(a.quantity),
                }
            )
        OnlineOrderLine.objects.create(
            order=order,
            line_no=index + 1,
            variant=p.input.variant,
            unit_id=q.unit_id,
            quantity=q.quantity,
            factor=q.factor,
            base_quantity=q.base_quantity,
            unit_price=q.unit_price,
            line_total=q.line_total,
            price_snapshot=q.as_snapshot(),
            allocations=held,
        )


# --- After the order is placed -------------------------------------------------------


def lock_order(order_id: Any) -> OnlineOrder:
    return OnlineOrder.objects.select_for_update().get(pk=order_id)


def _reservations(order: OnlineOrder) -> list[StockReservation]:
    ids = [a["reservation"] for line in order.lines.all() for a in line.allocations]
    return list(
        StockReservation.objects.select_for_update(of=("self",))
        .filter(pk__in=ids, status=ReservationStatus.ACTIVE)
        .select_related("location", "variant", "lot")
        .order_by("id")
    )


def _release_stock(order: OnlineOrder, user: Any) -> None:
    for reservation in _reservations(order):
        release(reservation, user=user)


def apply_payment(order_id: Any, amount: Decimal, currency: str) -> bool:
    """Confirm the order with a successful payment. Returns False when the order can no
    longer take it (already paid, cancelled or expired, or a different amount); the
    caller then refunds that payment. Runs inside the webhook's transaction."""
    order = lock_order(order_id)
    if order.status != OrderStatus.PENDING_PAYMENT:
        return False
    if amount != order.total or currency != order.currency:
        return False
    order.status = OrderStatus.CONFIRMED
    order.payment_status = OrderPaymentStatus.PAID
    order.paid_total = amount
    order.confirmed_at = timezone.now()
    order.save(
        update_fields=["status", "payment_status", "paid_total", "confirmed_at", "updated_at"]
    )
    record_event(
        "online_order.paid",
        organization_id=order.organization_id,
        branch_id=order.branch_id,
        entity=order,
        actor_label="payment provider",
        metadata={"number": order.number, "amount": str(amount)},
    )
    notifications.queue(order, NotificationKind.CONFIRMED)
    return True


def cancel_order(
    order: OnlineOrder,
    *,
    user: Any = None,
    reason: str,
    by_customer: bool = False,
    request: Any = None,
) -> OnlineOrder:
    """Cancel an unpaid order and release its stock. Paid orders are refunded instead
    (``apps.payments.services.request_refund``)."""
    with transaction.atomic():
        order = lock_order(order.pk)
        if order.status != OrderStatus.PENDING_PAYMENT:
            raise ShopConflict(
                "Only an order that is waiting for payment can be cancelled. "
                "A paid order is refunded.",
                "not_cancellable",
            )
        _close(order, OrderStatus.CANCELLED, user=user, reason=reason)
        record_event(
            "online_order.cancelled",
            actor=user,
            actor_label=order.contact_email if by_customer else "",
            organization_id=order.organization_id,
            branch_id=order.branch_id,
            entity=order,
            request=request,
            metadata={"number": order.number, "reason": reason, "by_customer": by_customer},
        )
        notifications.queue(order, NotificationKind.CANCELLED)
    return order


def cancel_for_refund(order: OnlineOrder, *, user: Any, reason: str) -> None:
    """A paid order being refunded before handover: release its stock. Inside the
    refund's transaction, with the order locked."""
    if order.fulfilment_status in (
        FulfilmentStatus.FULFILLED,
        FulfilmentStatus.PARTIALLY_FULFILLED,
    ):
        raise ShopConflict(
            "The goods were already handed over. Take them back as a return.", "already_fulfilled"
        )
    require_nothing_on_the_road(order)
    _close(order, OrderStatus.CANCELLED, user=user, reason=reason)
    order.payment_status = OrderPaymentStatus.REFUND_PENDING
    order.save(update_fields=["payment_status", "updated_at"])


def require_nothing_on_the_road(order: OnlineOrder) -> None:
    from apps.delivery.models import Delivery, DeliveryStatus

    if Delivery.objects.filter(order=order, status=DeliveryStatus.OUT_FOR_DELIVERY).exists():
        raise ShopConflict(
            "A delivery of this order is on the road. Record its outcome first.",
            "out_for_delivery",
        )


def _close(order: OnlineOrder, status_: str, *, user: Any, reason: str) -> None:
    from apps.delivery.services import close_for_order
    from apps.payments.models import OnlinePayment, PaymentStatus

    close_for_order(order, user=user, reason=reason)
    _release_stock(order, user)
    order.status = status_
    order.fulfilment_status = FulfilmentStatus.NOT_REQUIRED
    order.cancelled_at = timezone.now()
    order.cancelled_by = user if getattr(user, "is_authenticated", False) else None
    order.cancel_reason = reason[:200]
    order.save(
        update_fields=[
            "status",
            "fulfilment_status",
            "cancelled_at",
            "cancelled_by",
            "cancel_reason",
            "updated_at",
        ]
    )
    OnlinePayment.objects.filter(order=order, status=PaymentStatus.PENDING).update(
        status=PaymentStatus.CANCELLED, updated_at=timezone.now()
    )


def expire_unpaid_orders(now: datetime.datetime | None = None) -> int:
    """Cancel orders whose payment time ran out, releasing their stock."""
    now = now or timezone.now()
    count = 0
    for order_id in OnlineOrder.objects.filter(
        status=OrderStatus.PENDING_PAYMENT, expires_at__lt=now
    ).values_list("pk", flat=True):
        with transaction.atomic():
            order = lock_order(order_id)
            if order.status != OrderStatus.PENDING_PAYMENT or order.expires_at >= now:
                continue
            _close(order, OrderStatus.EXPIRED, user=None, reason="Not paid in time")
            record_event(
                "online_order.expired",
                organization_id=order.organization_id,
                branch_id=order.branch_id,
                entity=order,
                metadata={"number": order.number},
            )
            notifications.queue(order, NotificationKind.CANCELLED)
            count += 1
    return count


def expire_if_due(order: OnlineOrder) -> OnlineOrder:
    """Expire one order on access when its time ran out, so customers never see a
    stale 'waiting for payment'."""
    if order.status == OrderStatus.PENDING_PAYMENT and order.expires_at < timezone.now():
        expire_unpaid_orders()
        order.refresh_from_db()
    return order


def _require_paid_open(order: OnlineOrder) -> None:
    if order.status != OrderStatus.CONFIRMED or order.payment_status != OrderPaymentStatus.PAID:
        raise ShopConflict("The order must be paid and open.", "not_ready")


def mark_ready(order: OnlineOrder, *, user: Any, request: Any = None) -> OnlineOrder:
    with transaction.atomic():
        order = lock_order(order.pk)
        _require_paid_open(order)
        if order.fulfilment_method != FulfilmentMethod.PICKUP:
            raise ShopConflict(
                "Delivery orders go out with a pick list and a delivery.",
                "not_pickup",
            )
        if order.fulfilment_status != FulfilmentStatus.UNFULFILLED:
            raise ShopConflict("This order is already prepared.", "already_ready")
        order.fulfilment_status = FulfilmentStatus.READY_FOR_PICKUP
        order.ready_at = timezone.now()
        order.save(update_fields=["fulfilment_status", "ready_at", "updated_at"])
        record_event(
            "online_order.ready",
            actor=user,
            organization_id=order.organization_id,
            branch_id=order.branch_id,
            entity=order,
            request=request,
            metadata={"number": order.number},
        )
        notifications.queue(order, NotificationKind.READY)
    return order


def hand_over(order: OnlineOrder, *, user: Any, request: Any = None) -> OnlineOrder:
    """The customer collects the order: the reserved stock is issued."""
    with transaction.atomic():
        order = lock_order(order.pk)
        _require_paid_open(order)
        if order.fulfilment_method != FulfilmentMethod.PICKUP:
            raise ShopConflict(
                "Delivery orders go out with a pick list and a delivery.",
                "not_pickup",
            )
        if order.fulfilment_status == FulfilmentStatus.FULFILLED:
            raise ShopConflict("This order was already handed over.", "already_fulfilled")
        reservations = _reservations(order)
        lines: list[MovementLine] = []
        for reservation in reservations:
            release(reservation, user=user, consumed=True)
            lines.append(
                MovementLine(
                    reservation.location,
                    reservation.variant,
                    -reservation.quantity,
                    MovementType.SALES_ISSUE,
                    Bucket.ON_HAND,
                    reservation.lot,
                    note=order.number,
                )
            )
        if lines:
            post_movements(
                lines,
                user=user,
                document=DocumentRef("online_order", str(order.pk), order.number),
            )
        for line in order.lines.all():
            line.picked_quantity = line.delivered_quantity = line.base_quantity
            line.save(update_fields=["picked_quantity", "delivered_quantity", "updated_at"])
        order.fulfilment_status = FulfilmentStatus.FULFILLED
        order.status = OrderStatus.COMPLETED
        order.fulfilled_at = timezone.now()
        order.fulfilled_by = user
        order.save(
            update_fields=[
                "fulfilment_status",
                "status",
                "fulfilled_at",
                "fulfilled_by",
                "updated_at",
            ]
        )
        enqueue(order.organization_id, EventKind.PICKUP, order.pk, number=order.number)
        record_event(
            "online_order.handed_over",
            actor=user,
            organization_id=order.organization_id,
            branch_id=order.branch_id,
            entity=order,
            request=request,
            metadata={"number": order.number},
        )
    return order


def find_for_tracking(store: StoreSettings, number: str, email: str) -> OnlineOrder | None:
    return (
        OnlineOrder.objects.filter(
            organization_id=store.organization_id, number__iexact=number.strip()
        )
        .filter(Q(contact_email__iexact=email.strip()))
        .first()
    )
