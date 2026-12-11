"""Product import and export (CSV or XLSX).

One row is one variant (SKU). Rows sharing a ``product_ref`` become variants of
one new product; product-level columns are read from the first of those rows.
A row whose SKU already exists updates that variant and its product.

An import is all or nothing: every row is validated, and if any row has an
error nothing is saved and the report lists each problem with its row number.
``dry_run`` validates and reports without saving.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Collection
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any, BinaryIO

from django.db import transaction
from openpyxl import Workbook, load_workbook

from .models import (
    Barcode,
    Brand,
    Category,
    Product,
    ProductType,
    ProductVariant,
    UnitOfMeasure,
)

MAX_ROWS = 5000
MAX_BYTES = 5 * 1024 * 1024

COLUMNS = [
    "sku", "product_ref", "name", "name_ar", "description", "category", "brand",
    "product_type", "base_unit", "attributes", "barcode", "retail_price", "wholesale_price",
    "minimum_price", "purchase_price", "standard_cost", "warranty_months", "weight_kg",
    "is_active",
]  # fmt: skip
COST_COLUMNS = {"purchase_price", "standard_cost"}
PRICE_COLUMNS = [
    "retail_price",
    "wholesale_price",
    "minimum_price",
    "purchase_price",
    "standard_cost",
]
REQUIRED_FOR_NEW = ["name", "base_unit"]


class ImportFileError(ValueError):
    pass


@dataclass
class ImportReport:
    dry_run: bool
    rows: int = 0
    created_products: int = 0
    created_variants: int = 0
    updated_variants: int = 0
    errors: list[dict[str, Any]] = field(default_factory=list)

    @property
    def saved(self) -> bool:
        return not self.dry_run and not self.errors

    def as_dict(self) -> dict[str, Any]:
        return {
            "dry_run": self.dry_run,
            "saved": self.saved,
            "rows": self.rows,
            "created_products": self.created_products,
            "created_variants": self.created_variants,
            "updated_variants": self.updated_variants,
            "errors": self.errors,
        }


# --- Reading -----------------------------------------------------------------


def read_rows(
    upload: BinaryIO,
    filename: str,
    columns: Collection[str] | None = None,
    required: str = "sku",
) -> list[dict[str, str]]:
    """Rows of a CSV or XLSX file as dicts keyed by lower-case header. ``columns`` are the
    allowed headers (default: the product import's) and ``required`` must be present."""
    allowed = COLUMNS if columns is None else columns
    data = upload.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ImportFileError("The file is larger than 5 MB.")
    name = filename.lower()
    if name.endswith(".csv"):
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ImportFileError("Save the CSV file as UTF-8.") from exc
        reader = csv.reader(io.StringIO(text))
        table = list(reader)
    elif name.endswith(".xlsx"):
        try:
            book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        except Exception as exc:  # openpyxl raises several unrelated types
            raise ImportFileError("This is not a readable .xlsx file.") from exc
        sheet = book.worksheets[0]
        table = [
            ["" if cell is None else _cell_text(cell) for cell in row]
            for row in sheet.iter_rows(values_only=True)
        ]
    else:
        raise ImportFileError("Upload a .csv or .xlsx file.")

    while table and not any(c.strip() for c in table[-1]):
        table.pop()
    if not table:
        raise ImportFileError("The file is empty.")
    header = [h.strip().lower() for h in table[0]]
    unknown = [h for h in header if h and h not in allowed]
    if unknown:
        raise ImportFileError(f"Unknown columns: {', '.join(unknown)}.")
    if required not in header:
        raise ImportFileError(f"The file needs a '{required}' column.")
    rows: list[dict[str, str]] = []
    for raw in table[1:]:
        if not any(c.strip() for c in raw):
            rows.append({})
            continue
        rows.append(
            {h: (raw[i].strip() if i < len(raw) else "") for i, h in enumerate(header) if h}
        )
    if len(rows) > MAX_ROWS:
        raise ImportFileError(f"Import at most {MAX_ROWS} rows at a time.")
    return rows


def _cell_text(value: Any) -> str:
    if isinstance(value, float):
        # Excel stores numbers as binary floats; repr gives the shortest exact text.
        text = repr(value)
        return text[:-2] if text.endswith(".0") else text
    return str(value)


# --- Validating and saving ---------------------------------------------------


class _RowError(Exception):
    def __init__(self, column: str, message: str) -> None:
        self.column, self.message = column, message


def _decimal(row: dict[str, str], column: str) -> Decimal | None:
    value = row.get(column, "")
    if value == "":
        return None
    try:
        number = Decimal(value.replace(",", ""))
    except InvalidOperation as exc:
        raise _RowError(column, "Must be a number.") from exc
    if not number.is_finite() or number < 0:
        raise _RowError(column, "Must be zero or more.")
    if number != number.quantize(Decimal("0.0001")):
        raise _RowError(column, "Use at most 4 decimal places.")
    return number


def _attributes(value: str) -> dict[str, str]:
    """``colour=Beige; size=60x60``."""
    result: dict[str, str] = {}
    for part in value.split(";"):
        if not part.strip():
            continue
        if "=" not in part:
            raise _RowError("attributes", "Write attributes as name=value; name=value.")
        key, val = part.split("=", 1)
        result[key.strip()] = val.strip()
    return result


def _bool(row: dict[str, str], column: str) -> bool | None:
    value = row.get(column, "").lower()
    if value == "":
        return None
    if value in ("1", "true", "yes", "y", "active"):
        return True
    if value in ("0", "false", "no", "n", "archived"):
        return False
    raise _RowError(column, "Use yes or no.")


class _Lookups:
    def __init__(self, org_id: Any) -> None:
        self.org_id = org_id
        self.units = {
            u.code.lower(): u for u in UnitOfMeasure.objects.filter(organization_id=org_id)
        }
        self.categories = {
            c.slug.lower(): c for c in Category.objects.filter(organization_id=org_id)
        }
        for c in list(self.categories.values()):
            self.categories.setdefault(c.name.lower(), c)
        self.brands = {b.name.lower(): b for b in Brand.objects.filter(organization_id=org_id)}

    def unit(self, code: str) -> UnitOfMeasure:
        unit = self.units.get(code.lower())
        if unit is None:
            raise _RowError("base_unit", f"Unknown unit '{code}'.")
        return unit

    def category(self, value: str) -> Category | None:
        if not value:
            return None
        category = self.categories.get(value.lower())
        if category is None:
            raise _RowError("category", f"Unknown category '{value}'. Use its slug or name.")
        return category

    def brand(self, value: str) -> Brand | None:
        if not value:
            return None
        brand = self.brands.get(value.lower())
        if brand is None:
            raise _RowError("brand", f"Unknown brand '{value}'. Create it first.")
        return brand


def import_products(
    rows: list[dict[str, str]], *, org_id: Any, dry_run: bool, allow_cost: bool
) -> ImportReport:
    report = ImportReport(dry_run=dry_run, rows=sum(1 for r in rows if r))
    lookups = _Lookups(org_id)
    existing = {
        v.sku.upper(): v
        for v in ProductVariant.objects.filter(
            organization_id=org_id, sku__in=[r.get("sku", "").upper() for r in rows if r]
        ).select_related("product")
    }
    taken_barcodes = set(
        Barcode.objects.filter(
            organization_id=org_id, code__in=[r["barcode"] for r in rows if r.get("barcode")]
        ).values_list("code", flat=True)
    )
    seen_skus: dict[str, int] = {}
    seen_barcodes: dict[str, int] = {}
    new_products: dict[str, Product] = {}

    with transaction.atomic():
        for index, row in enumerate(rows, start=2):  # row 1 is the header
            if not row:
                continue
            try:
                with transaction.atomic():
                    _import_row(
                        row, index, org_id=org_id, lookups=lookups, existing=existing,
                        taken_barcodes=taken_barcodes, seen_skus=seen_skus,
                        seen_barcodes=seen_barcodes, new_products=new_products,
                        allow_cost=allow_cost, report=report,
                    )  # fmt: skip
            except _RowError as err:
                report.errors.append({"row": index, "column": err.column, "message": err.message})
        if report.errors or dry_run:
            transaction.set_rollback(True)
    return report


def _import_row(
    row: dict[str, str],
    index: int,
    *,
    org_id: Any,
    lookups: _Lookups,
    existing: dict[str, ProductVariant],
    taken_barcodes: set[str],
    seen_skus: dict[str, int],
    seen_barcodes: dict[str, int],
    new_products: dict[str, Product],
    allow_cost: bool,
    report: ImportReport,
) -> None:
    sku = row.get("sku", "").upper()
    if not sku or any(c.isspace() for c in sku) or len(sku) > 60:
        raise _RowError("sku", "Enter a SKU without spaces (60 characters at most).")
    if sku in seen_skus:
        raise _RowError("sku", f"Duplicate of row {seen_skus[sku]}.")
    seen_skus[sku] = index
    if not allow_cost and any(row.get(c) for c in COST_COLUMNS):
        raise _RowError("purchase_price", "You are not allowed to set costs.")

    prices = {c: _decimal(row, c) for c in PRICE_COLUMNS}
    weight = _decimal(row, "weight_kg")
    active = _bool(row, "is_active")
    attributes = _attributes(row["attributes"]) if row.get("attributes") else None
    warranty_text = row.get("warranty_months", "")
    if warranty_text and not warranty_text.isdigit():
        raise _RowError("warranty_months", "Enter a whole number of months.")
    product_type = row.get("product_type", "").lower()
    if product_type and product_type not in ProductType.values:
        raise _RowError("product_type", f"Use one of: {', '.join(ProductType.values)}.")
    barcode = row.get("barcode", "")
    if barcode:
        if barcode in seen_barcodes:
            raise _RowError("barcode", f"Duplicate of row {seen_barcodes[barcode]}.")
        seen_barcodes[barcode] = index

    variant = existing.get(sku)
    product_fields: dict[str, Any] = {}
    for column in ("name", "name_ar", "description"):
        if row.get(column):
            product_fields[column] = row[column]
    if "category" in row and row["category"]:
        product_fields["category"] = lookups.category(row["category"])
    if "brand" in row and row["brand"]:
        product_fields["brand"] = lookups.brand(row["brand"])
    if product_type:
        product_fields["product_type"] = product_type
    if warranty_text:
        product_fields["warranty_months"] = int(warranty_text)

    variant_fields: dict[str, Any] = {k: v for k, v in prices.items() if v is not None}
    if weight is not None:
        variant_fields["weight_kg"] = weight
    if attributes is not None:
        variant_fields["attributes"] = attributes

    if variant is not None:
        product = variant.product
        if row.get("base_unit") and row["base_unit"].lower() != product.base_unit.code.lower():
            raise _RowError("base_unit", "The base unit of an existing product cannot change here.")
        if (
            barcode
            and barcode in taken_barcodes
            and not variant.barcodes.filter(code=barcode).exists()
        ):
            raise _RowError("barcode", "This barcode is already assigned to another item.")
        for key, value in product_fields.items():
            setattr(product, key, value)
        if active is not None:
            variant_fields["is_active"] = active
        for key, value in variant_fields.items():
            setattr(variant, key, value)
        product.save()
        variant.save()
        report.updated_variants += 1
    else:
        if barcode and barcode in taken_barcodes:
            raise _RowError("barcode", "This barcode is already assigned to another item.")
        ref = row.get("product_ref", "")
        new_product = new_products.get(ref) if ref else None
        if new_product is None:
            for column in REQUIRED_FOR_NEW:
                if not row.get(column):
                    raise _RowError(column, "Required for a new product.")
            new_product = Product.objects.create(
                organization_id=org_id, base_unit=lookups.unit(row["base_unit"]), **product_fields
            )
            report.created_products += 1
            if ref:
                new_products[ref] = new_product
        variant = ProductVariant.objects.create(
            organization_id=org_id, product=new_product, sku=sku,
            is_active=active if active is not None else True, **variant_fields,
        )  # fmt: skip
        report.created_variants += 1
    if barcode and not variant.barcodes.filter(code=barcode).exists():
        Barcode.objects.create(organization_id=org_id, variant=variant, code=barcode)
        taken_barcodes.add(barcode)


# --- Export ------------------------------------------------------------------


def export_rows(products: Any, *, include_cost: bool) -> tuple[list[str], list[list[str]]]:
    columns = [c for c in COLUMNS if include_cost or c not in COST_COLUMNS]
    rows: list[list[str]] = []
    for product in products:
        variants = list(product.variants.all())
        for variant in variants:
            values = {
                "sku": variant.sku,
                "product_ref": str(product.pk) if len(variants) > 1 else "",
                "name": product.name,
                "name_ar": product.name_ar,
                "description": product.description,
                "category": product.category.slug if product.category else "",
                "brand": product.brand.name if product.brand else "",
                "product_type": product.product_type,
                "base_unit": product.base_unit.code,
                "attributes": "; ".join(f"{k}={v}" for k, v in variant.attributes.items()),
                "barcode": ", ".join(b.code for b in variant.barcodes.all() if b.unit_id is None),
                "warranty_months": str(product.warranty_months),
                "weight_kg": "" if variant.weight_kg is None else str(variant.weight_kg),
                "is_active": "yes" if (variant.is_active and product.is_active) else "no",
            }
            for column in PRICE_COLUMNS:
                value = getattr(variant, column)
                values[column] = "" if value is None else str(value)
            rows.append([values[c] for c in columns])
    return columns, rows


def to_csv(columns: list[str], rows: list[list[str]]) -> bytes:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(columns)
    for row in rows:
        writer.writerow([_safe_cell(v) for v in row])
    return ("﻿" + out.getvalue()).encode("utf-8")


def to_xlsx(columns: list[str], rows: list[list[str]]) -> bytes:
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = "Products"
    sheet.append(columns)
    for row in rows:
        sheet.append([_safe_cell(v) for v in row])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def _safe_cell(value: str) -> str:
    """Stop spreadsheet formula injection from product text."""
    if value and value[0] in "=+-@\t\r" and not _is_number(value):
        return "'" + value
    return value


def _is_number(value: str) -> bool:
    try:
        Decimal(value)
    except InvalidOperation:
        return False
    return True
