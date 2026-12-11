"""Recommended products for the online store.

Two kinds, both read from the store's own records (no tracking of shoppers, no new
infrastructure):

* **Bought together:** other products on the same baskets as the given products: paid
  online orders (confirmed or completed) and completed till sales of the last year. A
  product counts once per basket; the most common partners come first.
* **Similar:** products in the same category, then in sibling categories (same parent
  category), then of the same brand.

Only products sold online are returned, never the given products themselves, and nothing
about the baskets (customers, quantities or totals) is revealed: only the products.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from django.db.models import Q
from django.utils import timezone

from apps.catalog.models import Product
from apps.sales.models import SaleLine, SaleStatus

from . import services
from .models import OnlineOrderLine, OrderStatus, StoreSettings

LIMIT = 8
# How far back and how many recent baskets to read: enough for a useful signal,
# small enough to stay quick on a product page.
LOOKBACK_DAYS = 365
MAX_BASKETS = 500
# A partner must appear in at least this many baskets to count as "bought together".
MIN_BASKETS = 1


@dataclass
class Recommendations:
    bought_together: list[Any] = field(default_factory=list)
    similar: list[Any] = field(default_factory=list)


def _baskets(store: StoreSettings, product_ids: list[Any]) -> tuple[list[Any], list[Any]]:
    """Ids of recent online orders and till sales that contain any of the products."""
    since = timezone.now() - timedelta(days=LOOKBACK_DAYS)
    orders = list(
        OnlineOrderLine.objects.filter(
            variant__product_id__in=product_ids,
            order__organization_id=store.organization_id,
            order__status__in=[OrderStatus.CONFIRMED, OrderStatus.COMPLETED],
            order__created_at__gte=since,
        )
        .order_by("-order__created_at")
        .values_list("order_id", flat=True)
        .distinct()[:MAX_BASKETS]
    )
    sales = list(
        SaleLine.objects.filter(
            variant__product_id__in=product_ids,
            sale__organization_id=store.organization_id,
            sale__status=SaleStatus.COMPLETED,
            sale__created_at__gte=since,
        )
        .order_by("-sale__created_at")
        .values_list("sale_id", flat=True)
        .distinct()[:MAX_BASKETS]
    )
    return orders, sales


def bought_together(store: StoreSettings, product_ids: list[Any]) -> list[Any]:
    """Product ids most often in the same baskets as ``product_ids``, best first."""
    orders, sales = _baskets(store, product_ids)
    counts: Counter[Any] = Counter()
    for rows in (
        OnlineOrderLine.objects.filter(order_id__in=orders).values_list(
            "order_id", "variant__product_id"
        ),
        SaleLine.objects.filter(sale_id__in=sales).values_list("sale_id", "variant__product_id"),
    ):
        for _basket, product_id in set(rows):
            if product_id not in product_ids:
                counts[product_id] += 1
    return [
        pid
        for pid, n in sorted(counts.items(), key=lambda kv: (-kv[1], str(kv[0])))
        if n >= MIN_BASKETS
    ]


def similar(store: StoreSettings, products: list[Product]) -> list[Any]:
    """Product ids in the same category, then sibling categories, then the same brand."""
    categories = {p.category_id for p in products if p.category_id}
    parents = {p.category.parent_id for p in products if p.category and p.category.parent_id}
    brands = {p.brand_id for p in products if p.brand_id}
    if not (categories or brands):
        return []
    rows = (
        services.online_products(store)
        .exclude(pk__in=[p.pk for p in products])
        .filter(
            Q(category_id__in=categories)
            | Q(category__parent_id__in=parents)
            | Q(brand_id__in=brands)
        )
        .values_list("pk", "category_id", "category__parent_id", "brand_id", "name")
    )

    def rank(row: tuple[Any, ...]) -> tuple[int, str]:
        _pk, category, parent, brand, name = row
        if category in categories:
            return (0, name)
        if parent in parents:
            return (1, name)
        return (2, name) if brand in brands else (3, name)

    return [row[0] for row in sorted(rows, key=rank)]


def recommend(store: StoreSettings, products: list[Product], limit: int = LIMIT) -> Recommendations:
    """Up to ``limit`` product ids in all, bought-together ones first and never repeated."""
    ids = [p.pk for p in products]
    online = set(services.online_products(store).values_list("pk", flat=True))
    together = [pid for pid in bought_together(store, ids) if pid in online][:limit]
    rest = [pid for pid in similar(store, products) if pid not in together]
    return Recommendations(bought_together=together, similar=rest[: limit - len(together)])
