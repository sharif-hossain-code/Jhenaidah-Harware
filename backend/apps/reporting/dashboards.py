"""Five dashboards built from the same calculations as the reports, so a figure on a
dashboard always equals the total of the report it links to (KPI_DEFINITIONS.md)."""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
from typing import Any

from django.db.models import DecimalField, ExpressionWrapper, F, Sum
from django.db.models.functions import Coalesce
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.access.services import has_permission, has_permission_anywhere

from . import reports
from .reports import ZERO, Filters, money


def tile(key: str, label: str, value: Any, kind: str = "money", report: str = "") -> dict:
    return {"key": key, "label": label, "value": value, "kind": kind, "report": report}


def _need(user: Any, *codes: str, organization_wide: bool = False) -> None:
    check = has_permission if organization_wide else has_permission_anywhere
    if not all(check(user, c) for c in codes):
        raise PermissionDenied("You do not have permission for this dashboard.")


def sales(f: Filters) -> dict[str, Any]:
    _need(f.user, "sales.view")
    rows, totals = reports.sales_summary(f)
    by_channel: dict[str, Decimal] = defaultdict(Decimal)
    by_day: dict[str, Decimal] = defaultdict(Decimal)
    for r in rows:
        by_channel[r["channel"]] += Decimal(r["net"])
        by_day[r["date"]] += Decimal(r["net"])
    till = reports._sales_sources(f)["till"]["sales"]
    count = till.count()
    till_total = reports._sum(till, "total")
    branches: dict[str, Decimal] = defaultdict(Decimal)
    for channel, src in reports._sales_sources(f).items():
        if f.channel and f.channel != channel:
            continue
        for r in src["sales"].values("branch__code").annotate(v=Sum("total")):
            branches[r["branch__code"]] += r["v"]
        amount = reports.REFUND_AMOUNT[channel]
        field = "order__branch__code" if channel == "online" else "branch__code"
        for r in src["refunds"].values(field).annotate(v=Sum(amount)):
            branches[r[field]] -= r["v"]
    return {
        "key": "sales", "title": "Sales",
        "tiles": [
            tile("net", "Net sales", totals["net"], report="sales-summary"),
            tile("gross", "Sales before refunds", totals["gross"], report="sales-summary"),
            tile("refunds", "Refunds and credits", totals["refunds"], report="refunds"),
            tile("documents", "Sales documents", totals["documents"], "count", "sales-summary"),
            tile("average_ticket", "Average till sale",
                 money(till_total / count) if count else "0.00"),
        ],
        "series": [{"label": d, "value": money(v)} for d, v in sorted(by_day.items())],
        "breakdowns": [
            {"title": "By channel", "rows": [{"label": k, "value": money(v)}
                                             for k, v in sorted(by_channel.items())]},
            {"title": "By branch", "rows": [{"label": k, "value": money(v)}
                                            for k, v in sorted(branches.items())]},
        ],
    }  # fmt: skip


def stock(f: Filters) -> dict[str, Any]:
    _need(f.user, "inventory.view", "products.view_cost")
    rows, totals = reports.inventory_valuation(f)
    by_wh: dict[str, Decimal] = defaultdict(Decimal)
    quarantine = damaged = ZERO
    for r in rows:
        by_wh[r["warehouse"]] += Decimal(r["value"])
        quarantine += Decimal(r["quarantine"])
        damaged += Decimal(r["damaged"])
    low = reports.low_stock(f)[1]["items"]
    slow = reports.slow_moving(f)[1]
    return {
        "key": "stock", "title": "Stock",
        "tiles": [
            tile("value", "Stock value at cost", totals["value"], report="inventory-valuation"),
            tile("low", "Items below their reorder level", low, "count", "low-stock"),
            tile("slow_value", f"Not sold in {f.days} days", slow["value"], report="slow-moving"),
            tile("quarantine", "Units waiting for inspection", str(quarantine), "quantity"),
            tile("damaged", "Damaged units", str(damaged), "quantity"),
        ],
        "series": [],
        "breakdowns": [{"title": "Value by warehouse", "rows": [
            {"label": k, "value": money(v)} for k, v in sorted(by_wh.items())]}],
    }  # fmt: skip


def purchasing(f: Filters) -> dict[str, Any]:
    from apps.purchasing.models import OrderStatus, PurchaseOrderLine

    _need(f.user, "purchasing.view")
    rows, totals = reports.purchase_analysis(f)
    open_lines = PurchaseOrderLine.objects.filter(
        order__organization_id=f.organization_id,
        order__warehouse__in=reports._warehouses(f, "purchasing.view"),
        order__status__in=[OrderStatus.APPROVED, OrderStatus.PARTIALLY_RECEIVED],
    )  # fmt: skip
    outstanding = ExpressionWrapper(
        (F("quantity") - F("received_quantity") - F("rejected_quantity")) * F("unit_price")
        * (100 - F("discount_percent")) / 100 * F("order__exchange_rate"),
        output_field=DecimalField(max_digits=24, decimal_places=6),
    )  # fmt: skip
    agg = open_lines.aggregate(v=Coalesce(Sum(outstanding), ZERO, output_field=DecimalField()))
    orders = open_lines.values("order").distinct().count()
    top = sorted(rows, key=lambda r: Decimal(r["received"]), reverse=True)[:5]
    return {
        "key": "purchasing", "title": "Purchasing",
        "tiles": [
            tile("open_orders", "Orders waiting for goods", orders, "count"),
            tile("outstanding", "Still to receive", money(agg["v"])),
            tile("received", "Received at cost", totals["received"], report="purchase-analysis"),
            tile("billed", "Supplier bills", totals["billed"], report="purchase-analysis"),
            tile("returned", "Returned to suppliers", totals["returned"],
                 report="purchase-analysis"),
        ],
        "series": [],
        "breakdowns": [{"title": "Top suppliers by goods received", "rows": [
            {"label": r["supplier"], "value": r["received"]} for r in top]}],
    }  # fmt: skip


def customers(f: Filters) -> dict[str, Any]:
    from apps.customers.models import Customer

    _need(f.user, "customers.view", organization_wide=True)
    rows, totals = reports.customer_balances(f)
    overdue = Decimal(totals["total"]) - Decimal(totals["current"])
    lo, hi = f.bounds
    new = Customer.objects.filter(organization_id=f.organization_id, created_at__gte=lo,
                                  created_at__lt=hi).count()  # fmt: skip
    on_hold = Customer.objects.filter(organization_id=f.organization_id, credit_hold=True).count()
    top = sorted(rows, key=lambda r: Decimal(r["total"]), reverse=True)[:5]
    return {
        "key": "customers", "title": "Customers",
        "tiles": [
            tile("receivable", "Owed by customers", totals["total"], report="customer-balances"),
            tile("overdue", "Overdue", money(overdue), report="customer-balances"),
            tile("over_90", "Over 90 days", totals["over_90"], report="customer-balances"),
            tile("new", "New customers", new, "count"),
            tile("on_hold", "Accounts on hold", on_hold, "count"),
        ],
        "series": [],
        "breakdowns": [{"title": "Largest balances", "rows": [
            {"label": r["customer"], "value": r["total"]} for r in top]}],
    }  # fmt: skip


def finance(f: Filters) -> dict[str, Any]:
    from apps.accounting import reports as ledger

    _need(f.user, "accounting.view", organization_wide=True)
    pl = ledger.profit_and_loss(f.organization_id, date_from=f.date_from, date_to=f.date_to)
    receivable = ledger.ageing(f.organization_id, "receivable", as_of=f.date_to)["totals"]
    payable = ledger.ageing(f.organization_id, "payable", as_of=f.date_to)["totals"]
    revenue = Decimal(pl["revenue"])
    gross = Decimal(pl["gross_profit"])
    margin = str((gross / revenue * 100).quantize(Decimal("0.1"))) if revenue else ""
    return {
        "key": "finance", "title": "Finance (posted ledger)",
        "tiles": [
            tile("revenue", "Revenue", pl["revenue"]),
            tile("gross_profit", "Gross profit", pl["gross_profit"]),
            tile("gross_margin", "Gross margin %", margin, "percent"),
            tile("expenses", "Expenses", pl["expenses"]),
            tile("net_profit", "Net profit", pl["net_profit"]),
            tile("receivable", "Owed by customers", receivable["total"]),
            tile("payable", "Owed to suppliers", payable["total"]),
        ],
        "series": [],
        "breakdowns": [{"title": "Profit and loss", "rows": [
            {"label": s["label"], "value": s["total"]} for s in pl["sections"]]}],
    }  # fmt: skip


DASHBOARDS = {"sales": sales, "stock": stock, "purchasing": purchasing, "customers": customers,
              "finance": finance}  # fmt: skip


def build(key: str, f: Filters) -> dict[str, Any]:
    if key not in DASHBOARDS:
        raise ValidationError({"dashboard": "Unknown dashboard."})
    out = DASHBOARDS[key](f)
    return out | {"date_from": f.date_from.isoformat(), "date_to": f.date_to.isoformat()}
