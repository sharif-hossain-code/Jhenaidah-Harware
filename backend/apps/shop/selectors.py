"""Reads for returning trade buyers: "buy again" and quick order by SKU.

Both price through ``services.price_cart``, the engine the cart and checkout use, so a
signed-in business customer sees their own prices and nobody sees costs or exact stock.
Neither changes the cart: the browser adds the lines through ``PUT /shop/cart/``, and
checkout prices everything again.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from django.db.models import Q

from apps.catalog.models import Barcode, ProductVariant, UnitOfMeasure

from . import services
from .models import OnlineOrderLine, OrderStatus, ShopAccount, StoreSettings

BUY_AGAIN_LIMIT = 30
# How many past order lines to read; enough for years of a contractor's online orders.
BUY_AGAIN_SCAN = 2000
QUICK_ORDER_MAX_LINES = 100
MAX_QUANTITY = Decimal("100000")

# Arabic-Indic and Eastern Arabic-Indic digits, and the Arabic decimal separator.
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫", "01234567890123456789.")


@dataclass
class PastItem:
    variant_id: str
    unit_id: str
    last_quantity: Decimal
    last_ordered_at: Any
    times_ordered: int


def buy_again(store: StoreSettings, account: ShopAccount) -> list[PastItem]:
    """The items (variant and unit) on this account's paid online orders, newest first.

    Only orders that were paid count (confirmed or completed); cancelled, expired and
    unpaid orders do not. Lines are read for this account only.
    """
    rows = (
        OnlineOrderLine.objects.filter(
            order__account=account,
            order__organization_id=store.organization_id,
            order__status__in=[OrderStatus.CONFIRMED, OrderStatus.COMPLETED],
        )
        .order_by("-order__created_at", "line_no")
        .values_list("variant_id", "unit_id", "quantity", "order__created_at", "order_id")[
            :BUY_AGAIN_SCAN
        ]
    )
    items: dict[tuple[str, str], PastItem] = {}
    orders: dict[tuple[str, str], set[Any]] = {}
    for variant_id, unit_id, quantity, created_at, order_id in rows:
        key = (str(variant_id), str(unit_id))
        if key not in items:
            items[key] = PastItem(key[0], key[1], quantity, created_at, 0)
            orders[key] = set()
        orders[key].add(order_id)
    for key, item in items.items():
        item.times_ordered = len(orders[key])
    return list(items.values())


@dataclass
class QuickLine:
    """One line the buyer typed. ``error`` is empty when it can go to the cart."""

    row: int
    code: str
    quantity_text: str
    unit_code: str
    variant: ProductVariant | None = None
    unit: UnitOfMeasure | None = None
    quantity: Decimal | None = None
    error: str = ""  # unknown_code, not_sold_online, invalid_unit, invalid_quantity


def parse_quantity(text: str, decimal_places: int) -> Decimal | None:
    """A quantity above zero with no more decimals than the unit allows, else None."""
    cleaned = (text or "").strip().translate(_DIGITS).replace(",", ".")
    if not cleaned:
        return None
    try:
        value = Decimal(cleaned)
    except InvalidOperation:
        return None
    if not value.is_finite() or value <= 0 or value > MAX_QUANTITY:
        return None
    exponent = value.normalize().as_tuple().exponent
    if isinstance(exponent, int) and -exponent > decimal_places:
        return None
    return value


def resolve_quick_lines(store: StoreSettings, raw: list[dict[str, Any]]) -> list[QuickLine]:
    """Match each code to an item sold online: an exact SKU (any case) or a barcode (a box
    barcode chooses the box). Then check the unit and the quantity."""
    lines = [
        QuickLine(
            row=i,
            code=str(item.get("code", "")).strip()[:64],
            quantity_text=str(item.get("quantity", "")).strip()[:20],
            unit_code=str(item.get("unit", "") or "").strip()[:20],
        )
        for i, item in enumerate(raw)
    ]
    codes = {ln.code.upper() for ln in lines if ln.code}
    org_variants = ProductVariant.objects.filter(
        product__organization_id=store.organization_id, is_active=True
    )
    online_ids = set(services.online_variants(store).values_list("pk", flat=True))
    sku_match, barcode_match = Q(pk__in=[]), Q(pk__in=[])
    for code in codes:
        sku_match |= Q(sku__iexact=code)
        barcode_match |= Q(code__iexact=code)
    by_sku = {
        v.sku.upper(): v
        for v in org_variants.select_related("product__base_unit").filter(sku_match)
    }
    by_barcode = {
        b.code.upper(): b
        for b in Barcode.objects.select_related("variant__product__base_unit", "unit").filter(
            barcode_match, organization_id=store.organization_id
        )
    }
    units_cache: dict[Any, list[UnitOfMeasure]] = {}
    for ln in lines:
        key = ln.code.upper()
        unit: UnitOfMeasure | None = None
        variant = by_sku.get(key)
        if variant is None and key in by_barcode:
            barcode = by_barcode[key]
            variant, unit = barcode.variant, barcode.unit
        if variant is None or not ln.code:
            ln.error = "unknown_code"
            continue
        if variant.pk not in online_ids:
            ln.error = "not_sold_online"
            continue
        product = variant.product
        if product.pk not in units_cache:
            units_cache[product.pk] = services.sellable_units(product)
        sellable = units_cache[product.pk]
        if ln.unit_code:
            unit = next((u for u in sellable if u.code.lower() == ln.unit_code.lower()), None)
            if unit is None:
                ln.variant = variant
                ln.error = "invalid_unit"
                continue
        unit = unit or product.base_unit
        ln.variant, ln.unit = variant, unit
        ln.quantity = parse_quantity(ln.quantity_text, unit.decimal_places)
        if ln.quantity is None:
            ln.error = "invalid_quantity"
    return lines
