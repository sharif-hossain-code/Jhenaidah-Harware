"""Operational reports and dashboards (Phase 9). Definitions: docs/development/KPI_DEFINITIONS.md.

Every figure is calculated here from source records, never in the browser. Each report
says which permission it needs and narrows its rows to the branches or warehouses where
the user holds it. Reports that show cost or ledger balances are organization-wide.
"""

from __future__ import annotations

import datetime
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from django.db.models import DecimalField, ExpressionWrapper, F, Max, Q, QuerySet, Sum, Value
from django.db.models.functions import Coalesce
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.access.services import (
    has_permission,
    has_permission_anywhere,
    scoped_branches,
    scoped_warehouses,
)
from apps.accounting.posting import business_today, day_bounds, local_date

ZERO = Decimal(0)
CENT = Decimal("0.01")
SALES_DOCS = ["sale", "online_order", "delivery", "sales_invoice"]
RETURN_DOCS = ["sale_return", "return_request", "credit_note"]


def money(value: Decimal | None) -> str:
    return str((value or ZERO).quantize(CENT))


def qty(value: Decimal | None) -> str:
    return str((value or ZERO).quantize(Decimal("0.0001")))


@dataclass
class Filters:
    organization_id: Any
    user: Any
    date_from: datetime.date
    date_to: datetime.date
    branch: Any = None
    warehouse: Any = None
    category: Any = None
    channel: str = ""
    days: int = 90

    @property
    def bounds(self) -> tuple[datetime.datetime, ...]:
        return day_bounds(self.date_from, self.date_to)


@dataclass
class Report:
    key: str
    title: str
    columns: list[tuple[str, str]]  # (key, label)
    permission: str
    build: Callable[[Filters], tuple[list[dict[str, Any]], dict[str, Any]]]
    organization_wide: bool = False
    also: list[str] = field(default_factory=list)
    filters: list[str] = field(default_factory=lambda: ["date_from", "date_to"])


def parse_filters(request: Any, organization_id: Any) -> Filters:
    p = request.query_params
    today = business_today()

    def day(name: str, default: datetime.date) -> datetime.date:
        if not p.get(name):
            return default
        try:
            return datetime.date.fromisoformat(p[name])
        except ValueError as exc:
            raise ValidationError({name: "Use YYYY-MM-DD."}) from exc

    date_from, date_to = day("date_from", today.replace(day=1)), day("date_to", today)
    if date_to < date_from:
        raise ValidationError({"date_to": "The end is before the start."})
    if (date_to - date_from).days > 366 * 2:
        raise ValidationError({"date_from": "Choose at most two years."})
    days = p.get("days", "90")
    if not days.isdigit() or not 1 <= int(days) <= 730:
        raise ValidationError({"days": "Between 1 and 730."})
    return Filters(organization_id=organization_id, user=request.user, date_from=date_from,
                   date_to=date_to, branch=p.get("branch") or None,
                   warehouse=p.get("warehouse") or None, category=p.get("category") or None,
                   channel=p.get("channel", ""), days=int(days))  # fmt: skip


def check_access(report: Report, user: Any) -> None:
    codes = [report.permission, *report.also]
    if report.organization_wide:
        ok = all(has_permission(user, c) for c in codes)
    else:
        ok = all(has_permission_anywhere(user, c) for c in codes)
    if not ok:
        raise PermissionDenied("You do not have permission for this report.")


def _branches(f: Filters, code: str) -> QuerySet[Any]:
    qs = scoped_branches(f.user, code)
    return qs.filter(pk=f.branch) if f.branch else qs


def _warehouses(f: Filters, code: str) -> QuerySet[Any]:
    qs = scoped_warehouses(f.user, code)
    if f.warehouse:
        qs = qs.filter(pk=f.warehouse)
    if f.branch:
        qs = qs.filter(branch_id=f.branch)
    return qs


def _sum(qs: QuerySet[Any], expr: Any) -> Decimal:
    return qs.aggregate(v=Coalesce(Sum(expr), ZERO, output_field=DecimalField()))["v"]


# --- Sales ----------------------------------------------------------------------------


def _sales_sources(f: Filters) -> dict[str, dict[str, QuerySet[Any]]]:
    """The documents behind each channel's sales and refunds in the period."""
    from apps.orders.models import SalesCreditNote, SalesInvoice
    from apps.payments.models import PaymentRefund, RefundStatus
    from apps.sales.models import Sale, SaleReturn, SaleStatus
    from apps.shop.models import OnlineOrder

    lo, hi = f.bounds
    branches = _branches(f, "sales.view")
    org = {"organization_id": f.organization_id}
    return {
        "till": {
            "sales": Sale.objects.filter(**org, status=SaleStatus.COMPLETED, branch__in=branches,
                                         completed_at__gte=lo, completed_at__lt=hi),
            "refunds": SaleReturn.objects.filter(**org, branch__in=branches, created_at__gte=lo,
                                                 created_at__lt=hi),
        },
        "online": {
            "sales": OnlineOrder.objects.filter(**org, branch__in=branches, paid_total__gt=0,
                                                confirmed_at__gte=lo, confirmed_at__lt=hi),
            "refunds": PaymentRefund.objects.filter(**org, order__branch__in=branches,
                                                    status=RefundStatus.SUCCEEDED,
                                                    completed_at__gte=lo, completed_at__lt=hi),
        },
        "trade": {
            "sales": SalesInvoice.objects.filter(**org, branch__in=branches, date__gte=f.date_from,
                                                 date__lte=f.date_to),
            "refunds": SalesCreditNote.objects.filter(**org, branch__in=branches,
                                                      date__gte=f.date_from, date__lte=f.date_to),
        },
    }  # fmt: skip


CHANNELS = {"till": "Till", "online": "Online store", "trade": "Trade invoices"}
SALE_DATE = {"till": "completed_at", "online": "confirmed_at", "trade": "date"}
REFUND_DATE = {"till": "created_at", "online": "completed_at", "trade": "date"}
REFUND_AMOUNT = {"till": "refund_total", "online": "amount", "trade": "total"}


def _by_day(qs: QuerySet[Any], date_field: str, amount: str) -> dict[datetime.date, tuple]:
    out: dict[datetime.date, list] = defaultdict(lambda: [0, ZERO])
    for row in qs.values(date_field, amount):
        value = row[date_field]
        day = value if isinstance(value, datetime.date) and not isinstance(
            value, datetime.datetime) else local_date(value)  # fmt: skip
        out[day][0] += 1
        out[day][1] += row[amount]
    return {k: (v[0], v[1]) for k, v in out.items()}


def sales_summary(f: Filters) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    documents, t_gross, t_back = 0, ZERO, ZERO
    for channel, src in _sales_sources(f).items():
        if f.channel and f.channel != channel:
            continue
        sales = _by_day(src["sales"], SALE_DATE[channel], "total")
        refunds = _by_day(src["refunds"], REFUND_DATE[channel], REFUND_AMOUNT[channel])
        for day in sorted(set(sales) | set(refunds)):
            count, gross = sales.get(day, (0, ZERO))
            back = refunds.get(day, (0, ZERO))[1]
            rows.append({"date": day.isoformat(), "channel": CHANNELS[channel], "documents": count,
                         "gross": money(gross), "refunds": money(back),
                         "net": money(gross - back)})  # fmt: skip
            documents, t_gross, t_back = documents + count, t_gross + gross, t_back + back
    rows.sort(key=lambda r: (r["date"], r["channel"]))
    return rows, {"documents": documents, "gross": money(t_gross), "refunds": money(t_back),
                  "net": money(t_gross - t_back)}  # fmt: skip


def sales_by_employee(f: Filters) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Cashier and salesperson performance: till sales completed and trade invoices of
    sales orders each login took, less their refunds and credit notes."""
    src = _sales_sources(f)
    people: dict[Any, dict[str, Any]] = {}

    def person(user_id: Any, name: str) -> dict[str, Any]:
        return people.setdefault(user_id, {"employee": name, "till_sales": 0, "till": ZERO,
                                           "till_refunds": ZERO, "invoices": 0, "trade": ZERO,
                                           "credits": ZERO})  # fmt: skip

    def label(first: str, last: str, username: str) -> str:
        return f"{first} {last}".strip() or username

    for r in src["till"]["sales"].values("completed_by", "completed_by__first_name",
                                         "completed_by__last_name", "completed_by__username"
                                         ).annotate(n=Sum(Value(1)), v=Sum("total")):  # fmt: skip
        p = person(r["completed_by"], label(r["completed_by__first_name"],
                                            r["completed_by__last_name"],
                                            r["completed_by__username"]))  # fmt: skip
        p["till_sales"] += r["n"]
        p["till"] += r["v"]
    for r in src["till"]["refunds"].values("sale__completed_by", "sale__completed_by__first_name",
                                           "sale__completed_by__last_name",
                                           "sale__completed_by__username"
                                           ).annotate(v=Sum("refund_total")):  # fmt: skip
        p = person(r["sale__completed_by"], label(r["sale__completed_by__first_name"],
                                                  r["sale__completed_by__last_name"],
                                                  r["sale__completed_by__username"]))  # fmt: skip
        p["till_refunds"] += r["v"]
    for r in src["trade"]["sales"].values("order__created_by", "order__created_by__first_name",
                                          "order__created_by__last_name",
                                          "order__created_by__username"
                                          ).annotate(n=Sum(Value(1)), v=Sum("total")):  # fmt: skip
        p = person(r["order__created_by"], label(r["order__created_by__first_name"],
                                                 r["order__created_by__last_name"],
                                                 r["order__created_by__username"]))  # fmt: skip
        p["invoices"] += r["n"]
        p["trade"] += r["v"]
    for r in src["trade"]["refunds"].values(
        "invoice__order__created_by", "invoice__order__created_by__first_name",
        "invoice__order__created_by__last_name", "invoice__order__created_by__username",
    ).annotate(v=Sum("total")):  # fmt: skip
        p = person(r["invoice__order__created_by"],
                   label(r["invoice__order__created_by__first_name"],
                         r["invoice__order__created_by__last_name"],
                         r["invoice__order__created_by__username"]))  # fmt: skip
        p["credits"] += r["v"]
    rows = []
    total_net = ZERO
    for p in sorted(people.values(), key=lambda x: x["employee"]):
        net = p["till"] - p["till_refunds"] + p["trade"] - p["credits"]
        total_net += net
        avg = (p["till"] / p["till_sales"]) if p["till_sales"] else ZERO
        rows.append({"employee": p["employee"], "till_sales": p["till_sales"],
                     "till_total": money(p["till"]), "average_ticket": money(avg),
                     "till_refunds": money(p["till_refunds"]), "invoices": p["invoices"],
                     "trade_total": money(p["trade"]), "credit_notes": money(p["credits"]),
                     "net": money(net)})  # fmt: skip
    return rows, {"net": money(total_net)}


def product_profitability(f: Filters) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Revenue from till sale lines, trade invoice lines and handed-over online order
    lines, less returns and credits; cost from the stock ledger's sales issues less
    customer returns, in the same period."""
    from apps.inventory.models import MovementType, StockMovement
    from apps.orders.models import SalesCreditNoteLine, SalesInvoiceLine
    from apps.returns.models import ReturnRequestLine
    from apps.sales.models import SaleLine, SaleReturnLine, SaleStatus
    from apps.shop.models import OnlineOrderLine

    lo, hi = f.bounds
    org = f.organization_id
    revenue: dict[Any, Decimal] = defaultdict(Decimal)

    def add(qs: QuerySet[Any], variant: str, amount: str, sign: int = 1) -> None:
        if f.category:
            qs = qs.filter(**{f"{variant}__product__category_id": f.category})
        for r in qs.values(variant).annotate(v=Sum(amount)):
            revenue[r[variant]] += sign * (r["v"] or ZERO)

    add(SaleLine.objects.filter(sale__organization_id=org, sale__status=SaleStatus.COMPLETED,
                                sale__completed_at__gte=lo, sale__completed_at__lt=hi),
        "variant", "line_total")  # fmt: skip
    add(SaleReturnLine.objects.filter(sale_return__organization_id=org,
                                      sale_return__created_at__gte=lo,
                                      sale_return__created_at__lt=hi),
        "sale_line__variant", "amount", -1)  # fmt: skip
    add(
        SalesInvoiceLine.objects.filter(
            invoice__organization_id=org,
            invoice__date__gte=f.date_from,
            invoice__date__lte=f.date_to,
        ),
        "order_line__variant",
        "line_total",
    )
    add(SalesCreditNoteLine.objects.filter(credit_note__organization_id=org,
                                           credit_note__date__gte=f.date_from,
                                           credit_note__date__lte=f.date_to),
        "invoice_line__order_line__variant", "amount", -1)  # fmt: skip
    add(OnlineOrderLine.objects.filter(order__organization_id=org, order__fulfilled_at__gte=lo,
                                       order__fulfilled_at__lt=hi),
        "variant", "line_total")  # fmt: skip
    add(ReturnRequestLine.objects.filter(request__organization_id=org, request__refunded_at__gte=lo,
                                         request__refunded_at__lt=hi),
        "order_line__variant", "amount", -1)  # fmt: skip

    moves = StockMovement.objects.filter(
        Q(movement_type=MovementType.SALES_ISSUE, document_type__in=SALES_DOCS)
        | Q(movement_type=MovementType.CUSTOMER_RETURN, document_type__in=RETURN_DOCS),
        organization_id=org, posted_at__gte=lo, posted_at__lt=hi,
    )  # fmt: skip
    if f.category:
        moves = moves.filter(variant__product__category_id=f.category)
    cost: dict[Any, tuple[Decimal, Decimal]] = {
        r["variant"]: (-r["q"], -r["v"])
        for r in moves.values("variant").annotate(q=Sum("quantity"), v=Sum("value"))
    }
    from apps.catalog.models import ProductVariant

    variants = {v.pk: v for v in ProductVariant.objects.filter(
        pk__in=set(revenue) | set(cost)).select_related("product__category")}  # fmt: skip
    rows = []
    t_rev = t_cost = ZERO
    for pk, v in sorted(variants.items(), key=lambda kv: kv[1].sku):
        rev = revenue.get(pk, ZERO)
        sold, cogs = cost.get(pk, (ZERO, ZERO))
        margin = rev - cogs
        t_rev, t_cost = t_rev + rev, t_cost + cogs
        rows.append({"sku": v.sku, "product": v.display_name,
                     "category": v.product.category.name if v.product.category else "",
                     "quantity": qty(sold), "revenue": money(rev), "cost": money(cogs),
                     "margin": money(margin),
                     "margin_percent": str((margin / rev * 100).quantize(Decimal("0.1")))
                     if rev else ""})  # fmt: skip
    rows.sort(key=lambda r: Decimal(r["margin"]), reverse=True)
    pct = str(((t_rev - t_cost) / t_rev * 100).quantize(Decimal("0.1"))) if t_rev else ""
    return rows, {"revenue": money(t_rev), "cost": money(t_cost), "margin": money(t_rev - t_cost),
                  "margin_percent": pct}  # fmt: skip


def refunds(f: Filters) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    src = _sales_sources(f)
    rows = []
    for r in src["till"]["refunds"].select_related("branch", "sale"):
        rows.append({"date": local_date(r.created_at).isoformat(), "kind": "Till refund",
                     "number": r.number, "source": r.sale.number, "branch": r.branch.code,
                     "amount": money(r.refund_total), "reason": r.reason})  # fmt: skip
    for r in src["online"]["refunds"].select_related("order__branch", "order"):
        rows.append({"date": local_date(r.completed_at).isoformat(), "kind": "Online refund",
                     "number": r.idempotency_key[:20], "source": r.order.number,
                     "branch": r.order.branch.code, "amount": money(r.amount),
                     "reason": r.reason})  # fmt: skip
    for r in src["trade"]["refunds"].select_related("branch", "invoice"):
        rows.append({"date": r.date.isoformat(), "kind": "Credit note", "number": r.number,
                     "source": r.invoice.number, "branch": r.branch.code,
                     "amount": money(r.total), "reason": r.reason})  # fmt: skip
    rows.sort(key=lambda r: (r["date"], r["number"]))
    return rows, {"amount": money(sum((Decimal(r["amount"]) for r in rows), ZERO))}


# --- Stock ----------------------------------------------------------------------------


def inventory_valuation(f: Filters) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Quantity from stock balances; value from the movement ledger, so the total is the
    ledger's stock value (and the inventory accounts once everything is posted)."""
    from apps.inventory.models import StockBalance, StockMovement

    warehouses = _warehouses(f, "inventory.view")
    moves = StockMovement.objects.filter(organization_id=f.organization_id,
                                         warehouse__in=warehouses)  # fmt: skip
    balances = StockBalance.objects.filter(warehouse__in=warehouses)
    if f.category:
        moves = moves.filter(variant__product__category_id=f.category)
        balances = balances.filter(variant__product__category_id=f.category)
    value = {(r["warehouse"], r["variant"]): r["v"]
             for r in moves.values("warehouse", "variant").annotate(v=Sum("value"))}  # fmt: skip
    quantities: dict[tuple, dict[str, Decimal]] = defaultdict(
        lambda: {"on_hand": ZERO, "quarantine": ZERO, "damaged": ZERO, "reserved": ZERO}
    )
    for r in balances.values("warehouse", "variant").annotate(
        a=Sum("on_hand"), q=Sum("quarantine"), d=Sum("damaged"), r=Sum("reserved")
    ):  # fmt: skip
        quantities[(r["warehouse"], r["variant"])] = {
            "on_hand": r["a"],
            "quarantine": r["q"],
            "damaged": r["d"],
            "reserved": r["r"],
        }
    from apps.catalog.models import ProductVariant
    from apps.organizations.models import Warehouse

    keys = [k for k in set(value) | set(quantities)
            if value.get(k, ZERO) or any(quantities[k].values())]  # fmt: skip
    names = {w.pk: w.code for w in Warehouse.objects.filter(pk__in={k[0] for k in keys})}
    variants = {
        v.pk: v
        for v in ProductVariant.objects.filter(pk__in={k[1] for k in keys}).select_related(
            "product"
        )
    }
    rows, total = [], ZERO
    for wh, var in sorted(keys, key=lambda k: (names[k[0]], variants[k[1]].sku)):
        q = quantities[(wh, var)]
        v = value.get((wh, var), ZERO)
        units = q["on_hand"] + q["quarantine"] + q["damaged"]
        total += v
        rows.append({"warehouse": names[wh], "sku": variants[var].sku,
                     "product": variants[var].display_name, "on_hand": qty(q["on_hand"]),
                     "reserved": qty(q["reserved"]), "quarantine": qty(q["quarantine"]),
                     "damaged": qty(q["damaged"]),
                     "average_cost": str((v / units).quantize(Decimal("0.0001"))) if units else "",
                     "value": money(v)})  # fmt: skip
    return rows, {"value": money(total)}


def low_stock(f: Filters) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Reorder rules whose available quantity (on hand less reserved) is below the minimum."""
    from apps.inventory.models import ReorderRule, StockBalance

    rules = ReorderRule.objects.filter(organization_id=f.organization_id,
                                       warehouse__in=_warehouses(f, "inventory.view")
                                       ).select_related("warehouse", "variant")  # fmt: skip
    if f.category:
        rules = rules.filter(variant__product__category_id=f.category)
    found = list(rules.select_related("variant__product"))
    held = {
        (r["warehouse"], r["variant"]): r["a"] - r["r"]
        for r in StockBalance.objects.filter(
            warehouse_id__in={rule.warehouse_id for rule in found},
            variant_id__in={rule.variant_id for rule in found},
        )
        .values("warehouse", "variant")
        .annotate(a=Coalesce(Sum("on_hand"), ZERO), r=Coalesce(Sum("reserved"), ZERO))
    }
    rows = []
    for rule in found:
        available = held.get((rule.warehouse_id, rule.variant_id), ZERO)
        if available < rule.min_quantity:
            rows.append({"warehouse": rule.warehouse.code, "sku": rule.variant.sku,
                         "product": rule.variant.display_name, "available": qty(available),
                         "minimum": qty(rule.min_quantity),
                         "short_by": qty(rule.min_quantity - available),
                         "reorder_quantity": qty(rule.reorder_quantity)})  # fmt: skip
    rows.sort(key=lambda r: (r["warehouse"], r["sku"]))
    return rows, {"items": len(rows)}


def slow_moving(f: Filters) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Stock on hand that has not been issued to a customer in the last ``days`` days."""
    from apps.inventory.models import MovementType, StockMovement

    cutoff = day_bounds(business_today() - datetime.timedelta(days=f.days), business_today())[0]
    rows, total = inventory_valuation(f)[0], ZERO
    warehouses = _warehouses(f, "inventory.view")
    last = {
        (r["warehouse__code"], r["variant__sku"]): r["at"]
        for r in StockMovement.objects.filter(
            organization_id=f.organization_id, warehouse__in=warehouses,
            movement_type=MovementType.SALES_ISSUE,
        ).values("warehouse__code", "variant__sku").annotate(at=Max("posted_at"))
    }  # fmt: skip
    out = []
    for r in rows:
        if Decimal(r["on_hand"]) <= 0:
            continue
        at = last.get((r["warehouse"], r["sku"]))
        if at is not None and at >= cutoff:
            continue
        total += Decimal(r["value"])
        out.append({"warehouse": r["warehouse"], "sku": r["sku"], "product": r["product"],
                    "on_hand": r["on_hand"], "value": r["value"],
                    "last_sold": local_date(at).isoformat() if at else "Never"})  # fmt: skip
    return out, {"value": money(total), "items": len(out)}


# --- Purchasing, customers, warranty ----------------------------------------------------


def purchase_analysis(f: Filters) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Per supplier: orders approved, value ordered, value received at landed cost,
    supplier bills and returns, all in QAR, in the period."""
    from apps.purchasing.models import (
        GoodsReceiptLine,
        PurchaseOrderLine,
        SupplierInvoice,
        SupplierReturnLine,
    )

    lo, hi = f.bounds
    org = f.organization_id
    warehouses = _warehouses(f, "purchasing.view")
    rows: dict[Any, dict[str, Any]] = {}

    def row(supplier_id: Any, name: str) -> dict[str, Any]:
        return rows.setdefault(supplier_id, {"supplier": name, "orders": set(), "ordered": ZERO,
                                             "received": ZERO, "bills": 0, "billed": ZERO,
                                             "returned": ZERO})  # fmt: skip

    ordered = ExpressionWrapper(
        F("quantity") * F("unit_price") * (Value(Decimal(100)) - F("discount_percent"))
        / Value(Decimal(100)) * F("order__exchange_rate"),
        output_field=DecimalField(max_digits=24, decimal_places=6),
    )  # fmt: skip
    for r in (
        PurchaseOrderLine.objects.filter(
            order__organization_id=org,
            order__warehouse__in=warehouses,
            order__approved_at__gte=lo,
            order__approved_at__lt=hi,
        )
        .values("order__supplier", "order__supplier__name", "order")
        .annotate(v=Sum(ordered))
    ):
        x = row(r["order__supplier"], r["order__supplier__name"])
        x["orders"].add(r["order"])
        x["ordered"] += r["v"]
    for r in GoodsReceiptLine.objects.filter(
        receipt__organization_id=org, receipt__warehouse__in=warehouses,
        receipt__received_at__gte=lo, receipt__received_at__lt=hi,
    ).values("receipt__purchase_order__supplier",
             "receipt__purchase_order__supplier__name").annotate(v=Sum("value")):  # fmt: skip
        row(r["receipt__purchase_order__supplier"],
            r["receipt__purchase_order__supplier__name"])["received"] += r["v"]  # fmt: skip
    for r in SupplierInvoice.objects.filter(
        organization_id=org, purchase_order__warehouse__in=warehouses,
        invoice_date__gte=f.date_from, invoice_date__lte=f.date_to,
    ).exclude(status="cancelled").values("supplier", "supplier__name").annotate(
        n=Sum(Value(1)), v=Sum(F("total") * F("purchase_order__exchange_rate"))):  # fmt: skip
        x = row(r["supplier"], r["supplier__name"])
        x["bills"] += r["n"]
        x["billed"] += r["v"]
    for r in SupplierReturnLine.objects.filter(
        supplier_return__organization_id=org, supplier_return__warehouse__in=warehouses,
        supplier_return__created_at__gte=lo, supplier_return__created_at__lt=hi,
    ).values("supplier_return__supplier", "supplier_return__supplier__name").annotate(
        v=Sum("value")):  # fmt: skip
        row(r["supplier_return__supplier"],
            r["supplier_return__supplier__name"])["returned"] += r["v"]  # fmt: skip
    out, totals = [], {"ordered": ZERO, "received": ZERO, "billed": ZERO, "returned": ZERO}
    for x in sorted(rows.values(), key=lambda x: x["supplier"]):
        for k in totals:
            totals[k] += x[k]
        out.append({"supplier": x["supplier"], "orders": len(x["orders"]),
                    "ordered": money(x["ordered"]), "received": money(x["received"]),
                    "bills": x["bills"], "billed": money(x["billed"]),
                    "returned": money(x["returned"])})  # fmt: skip
    return out, {k: money(v) for k, v in totals.items()}


def customer_balances(f: Filters) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Open receivables from the ledger, aged by due date, as at the end date."""
    from apps.accounting import reports as ledger

    aged = ledger.ageing(f.organization_id, "receivable", as_of=f.date_to)
    rows = [{"customer": r["party_name"], "current": r["current"], "days_1_30": r["1_30"],
             "days_31_60": r["31_60"], "days_61_90": r["61_90"], "over_90": r["over_90"],
             "total": r["total"]} for r in aged["rows"]]  # fmt: skip
    t = aged["totals"]
    return rows, {
        "current": t["current"],
        "days_1_30": t["1_30"],
        "days_31_60": t["31_60"],
        "days_61_90": t["61_90"],
        "over_90": t["over_90"],
        "total": t["total"],
    }


def warranty_claims(f: Filters) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    from apps.warranty.models import WarrantyClaim

    lo, hi = f.bounds
    qs = WarrantyClaim.objects.filter(organization_id=f.organization_id,
                                      branch__in=_branches(f, "warranty.view"),
                                      created_at__gte=lo, created_at__lt=hi
                                      ).select_related("branch", "variant")  # fmt: skip
    rows = [{"date": local_date(c.created_at).isoformat(), "number": c.number,
             "branch": c.branch.code, "sku": c.variant.sku, "policy": c.policy_snapshot.get(
                 "code", ""), "status": c.get_status_display(),
             "days_open": ((local_date(c.completed_at) if c.completed_at else business_today())
                           - local_date(c.created_at)).days}
            for c in qs.order_by("created_at")]  # fmt: skip
    done = [r["days_open"] for r in rows if r["status"] == "Completed"]
    return rows, {
        "claims": len(rows),
        "completed": len(done),
        "average_days_to_complete": str(round(sum(done) / len(done), 1)) if done else "",
    }


REPORTS: dict[str, Report] = {
    r.key: r
    for r in [
        Report("sales-summary", "Sales summary by day and channel",
               [("date", "Date"), ("channel", "Channel"), ("documents", "Documents"),
                ("gross", "Sales"), ("refunds", "Refunds and credits"), ("net", "Net sales")],
               "sales.view", sales_summary, also=["reports.view"],
               filters=["date_from", "date_to", "branch", "channel"]),
        Report("sales-by-employee", "Sales by employee",
               [("employee", "Employee"), ("till_sales", "Till sales"),
                ("till_total", "Till total"), ("average_ticket", "Average ticket"),
                ("till_refunds", "Till refunds"), ("invoices", "Trade invoices"),
                ("trade_total", "Trade total"), ("credit_notes", "Credit notes"),
                ("net", "Net")],
               "sales.view", sales_by_employee, also=["reports.view"],
               filters=["date_from", "date_to", "branch"]),
        Report("product-profitability", "Product profitability",
               [("sku", "SKU"), ("product", "Product"), ("category", "Category"),
                ("quantity", "Quantity sold (base units)"), ("revenue", "Revenue"),
                ("cost", "Cost"), ("margin", "Gross margin"), ("margin_percent", "Margin %")],
               "reports.view", product_profitability, organization_wide=True,
               also=["products.view_cost"], filters=["date_from", "date_to", "category"]),
        Report("refunds", "Refunds and credit notes",
               [("date", "Date"), ("kind", "Kind"), ("number", "Number"), ("source", "Sale"),
                ("branch", "Branch"), ("amount", "Amount"), ("reason", "Reason")],
               "sales.view", refunds, also=["reports.view"],
               filters=["date_from", "date_to", "branch"]),
        Report("inventory-valuation", "Inventory valuation",
               [("warehouse", "Warehouse"), ("sku", "SKU"), ("product", "Product"),
                ("on_hand", "On hand"), ("reserved", "Reserved"), ("quarantine", "Quarantine"),
                ("damaged", "Damaged"), ("average_cost", "Average cost"), ("value", "Value")],
               "inventory.view", inventory_valuation, also=["reports.view", "products.view_cost"],
               filters=["warehouse", "branch", "category"]),
        Report("low-stock", "Low stock",
               [("warehouse", "Warehouse"), ("sku", "SKU"), ("product", "Product"),
                ("available", "Available"), ("minimum", "Minimum"), ("short_by", "Short by"),
                ("reorder_quantity", "Reorder quantity")],
               "inventory.view", low_stock, also=["reports.view"],
               filters=["warehouse", "branch", "category"]),
        Report("slow-moving", "Slow-moving stock",
               [("warehouse", "Warehouse"), ("sku", "SKU"), ("product", "Product"),
                ("on_hand", "On hand"), ("value", "Value"), ("last_sold", "Last sold")],
               "inventory.view", slow_moving, also=["reports.view", "products.view_cost"],
               filters=["warehouse", "branch", "category", "days"]),
        Report("purchase-analysis", "Purchase analysis by supplier",
               [("supplier", "Supplier"), ("orders", "Orders approved"),
                ("ordered", "Ordered"), ("received", "Received at cost"), ("bills", "Bills"),
                ("billed", "Billed"), ("returned", "Returned")],
               "purchasing.view", purchase_analysis, also=["reports.view"],
               filters=["date_from", "date_to", "warehouse", "branch"]),
        Report("customer-balances", "Customer balances and ageing",
               [("customer", "Customer"), ("current", "Not yet due"), ("days_1_30", "1–30 days"),
                ("days_31_60", "31–60 days"), ("days_61_90", "61–90 days"),
                ("over_90", "Over 90 days"), ("total", "Total")],
               "reports.view", customer_balances, organization_wide=True,
               also=["customers.view"], filters=["date_to"]),
        Report("warranty-claims", "Warranty claims",
               [("date", "Taken in"), ("number", "Claim"), ("branch", "Branch"), ("sku", "SKU"),
                ("policy", "Policy"), ("status", "Status"), ("days_open", "Days open")],
               "warranty.view", warranty_claims, also=["reports.view"],
               filters=["date_from", "date_to", "branch"]),
    ]
}  # fmt: skip


def run(key: str, f: Filters) -> dict[str, Any]:
    report = REPORTS.get(key)
    if report is None:
        raise ValidationError({"report": "Unknown report."})
    check_access(report, f.user)
    rows, totals = report.build(f)
    return {"key": report.key, "title": report.title, "date_from": f.date_from.isoformat(),
            "date_to": f.date_to.isoformat(), "filters": report.filters,
            "columns": [{"key": k, "label": label} for k, label in report.columns],
            "rows": rows, "totals": totals}  # fmt: skip
