"""Go-live data import: customers, suppliers and opening stock from CSV or XLSX
(docs/operations/DATA_MIGRATION_PLAN.md). Products use the existing catalogue import.

Every import is all or nothing: the whole file is checked first and nothing is saved
when any row has a problem. Each saved file is audited. Opening stock posts ``opening``
movements, which the accounting outbox posts against opening equity (rules.py), and is
refused for an item that already has stock movements in that warehouse. Lot- and
serial-tracked items are refused here and are counted in with a stocktake instead.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

from django.db import transaction

from apps.audit.services import record_event

CODE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,19}$")


@dataclass
class ImportReport:
    kind: str
    rows: int = 0
    created: int = 0
    updated: int = 0
    errors: list[str] = field(default_factory=list)
    saved: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "rows": self.rows,
            "created": self.created,
            "updated": self.updated,
            "errors": self.errors,
            "saved": self.saved,
        }


class RowError(Exception):
    pass


def _required(row: dict[str, str], name: str) -> str:
    value = (row.get(name) or "").strip()
    if not value:
        raise RowError(f"{name} is required")
    return value


def _decimal(row: dict[str, str], name: str, default: str = "0", minimum: str = "0") -> Decimal:
    raw = (row.get(name) or "").strip() or default
    try:
        value = Decimal(raw.replace(",", ""))
    except InvalidOperation as exc:
        raise RowError(f"{name} {raw!r} is not a number") from exc
    if value < Decimal(minimum):
        raise RowError(f"{name} cannot be below {minimum}")
    return value


def _int(row: dict[str, str], name: str) -> int:
    value = _decimal(row, name)
    if value != value.to_integral_value() or value > 365:
        raise RowError(f"{name} must be a whole number of days up to 365")
    return int(value)


def _code(row: dict[str, str]) -> str:
    code = _required(row, "code")
    if not CODE.match(code):
        raise RowError("code may use letters, digits, '.', '_' and '-' (up to 20)")
    return code.upper()


def _run(
    kind: str,
    rows: list[dict[str, str]],
    handle: Callable[[dict[str, str]], str],
    *,
    commit: bool,
    user: Any,
    organization_id: Any,
    source: str,
) -> ImportReport:
    report = ImportReport(kind=kind, rows=len(rows))
    seen: set[str] = set()
    with transaction.atomic():
        for number, row in enumerate(rows, start=2):  # row 1 is the header
            key = (row.get("code") or row.get("sku", "") + "@" + row.get("warehouse", "")).upper()
            if key in seen:
                report.errors.append(f"row {number}: {key} appears more than once")
                continue
            seen.add(key)
            try:
                with transaction.atomic():
                    outcome = handle(row)
            except RowError as exc:
                report.errors.append(f"row {number}: {exc}")
                continue
            if outcome == "created":
                report.created += 1
            else:
                report.updated += 1
        if report.errors or not commit:
            transaction.set_rollback(True)
            return report
        report.saved = True
        record_event(
            f"{kind}.imported",
            actor=user,
            organization_id=organization_id,
            metadata={
                "rows": report.rows,
                "created": report.created,
                "updated": report.updated,
                "file": source,
            },
        )
    return report


def import_customers(
    rows: list[dict[str, str]], *, org: Any, user: Any, commit: bool, source: str = ""
) -> ImportReport:
    from apps.customers.models import Customer, CustomerType
    from apps.customers.services import set_credit

    types = {c.value for c in CustomerType}

    def handle(row: dict[str, str]) -> str:
        code = _code(row)
        kind = (row.get("customer_type") or "retail").strip().lower()
        if kind not in types:
            raise RowError(f"customer_type must be one of {', '.join(sorted(types))}")
        limit = _decimal(row, "credit_limit")
        terms = _int(row, "payment_terms_days")
        fields = {
            "name": _required(row, "name"),
            "name_ar": (row.get("name_ar") or "").strip(),
            "customer_type": kind,
            "phone": (row.get("phone") or "").strip(),
            "email": (row.get("email") or "").strip(),
            "commercial_registration": (row.get("commercial_registration") or "").strip(),
            "tax_number": (row.get("tax_number") or "").strip(),
        }
        existing = Customer.objects.filter(organization=org, code__iexact=code).first()
        created = existing is None
        if existing is None:
            customer = Customer.objects.create(organization=org, code=code, **fields)
        else:
            customer = existing
            for k, v in fields.items():
                setattr(customer, k, v)
            customer.save()
        if (customer.credit_limit, customer.payment_terms_days) != (limit, terms):
            set_credit(
                customer,
                user=user,
                reason="Imported at go-live",
                credit_limit=limit,
                payment_terms_days=terms,
            )
        return "created" if created else "updated"

    return _run(
        "customer", rows, handle, commit=commit, user=user, organization_id=org.pk, source=source
    )


def import_suppliers(
    rows: list[dict[str, str]], *, org: Any, user: Any, commit: bool, source: str = ""
) -> ImportReport:
    from apps.suppliers.models import Supplier

    def handle(row: dict[str, str]) -> str:
        code = _code(row)
        currency = (row.get("currency") or "QAR").strip().upper()
        if not re.fullmatch(r"[A-Z]{3}", currency):
            raise RowError("currency must be a 3-letter code such as QAR")
        fields = {
            "name": _required(row, "name"),
            "name_ar": (row.get("name_ar") or "").strip(),
            "currency": currency,
            "phone": (row.get("phone") or "").strip(),
            "email": (row.get("email") or "").strip(),
            "address": (row.get("address") or "").strip(),
            "tax_number": (row.get("tax_number") or "").strip(),
            "payment_terms_days": _int(row, "payment_terms_days"),
        }
        _, created = Supplier.objects.update_or_create(organization=org, code=code, defaults=fields)
        return "created" if created else "updated"

    return _run(
        "supplier", rows, handle, commit=commit, user=user, organization_id=org.pk, source=source
    )


def import_opening_stock(
    rows: list[dict[str, str]], *, org: Any, user: Any, commit: bool, source: str = ""
) -> ImportReport:
    from apps.catalog.models import ProductVariant
    from apps.inventory.models import MovementType, StockMovement
    from apps.inventory.services import MovementLine, StockError, default_location, post_movements
    from apps.organizations.models import Warehouse

    warehouses = {w.code.upper(): w for w in Warehouse.objects.filter(organization=org)}

    def handle(row: dict[str, str]) -> str:
        warehouse = warehouses.get(_required(row, "warehouse").upper())
        if warehouse is None:
            raise RowError(f"no warehouse {row['warehouse']!r}")
        sku = _required(row, "sku")
        variant = ProductVariant.objects.filter(organization=org, sku__iexact=sku).first()
        if variant is None:
            raise RowError(f"no product with SKU {sku!r}; import products first")
        if StockMovement.objects.filter(warehouse=warehouse, variant=variant).exists():
            raise RowError(f"{sku} already has stock movements in {warehouse.code}")
        quantity = _decimal(row, "quantity", default="", minimum="0.0001")
        cost = _decimal(row, "unit_cost", default="")
        try:
            post_movements(
                [
                    MovementLine(
                        default_location(warehouse),
                        variant,
                        quantity,
                        MovementType.OPENING,
                        unit_cost=cost,
                        note="Opening stock import",
                    )
                ],
                user=user,
            )
        except (StockError, ValueError) as exc:
            raise RowError(str(exc)) from exc
        return "created"

    return _run(
        "opening_stock",
        rows,
        handle,
        commit=commit,
        user=user,
        organization_id=org.pk,
        source=source,
    )


# kind: (importer, allowed columns, required column)
IMPORTERS: dict[str, tuple[Callable[..., ImportReport], set[str], str]] = {
    "customers": (
        import_customers,
        {
            "code",
            "name",
            "name_ar",
            "customer_type",
            "phone",
            "email",
            "commercial_registration",
            "tax_number",
            "credit_limit",
            "payment_terms_days",
        },
        "code",
    ),
    "suppliers": (
        import_suppliers,
        {
            "code",
            "name",
            "name_ar",
            "currency",
            "phone",
            "email",
            "address",
            "tax_number",
            "payment_terms_days",
        },
        "code",
    ),
    "opening-stock": (import_opening_stock, {"warehouse", "sku", "quantity", "unit_cost"}, "sku"),
}
