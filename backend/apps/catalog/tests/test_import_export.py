"""CSV/XLSX product import (all or nothing, row-level errors) and export."""

import csv
import io
from decimal import Decimal as D

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import load_workbook

from apps.audit.models import AuditEvent
from apps.catalog.models import Barcode, Brand, Category, Product, ProductVariant

pytestmark = pytest.mark.django_db

URL = "/api/v1/products/import/"


def csv_file(rows, name="products.csv"):
    out = io.StringIO()
    csv.writer(out).writerows(rows)
    return SimpleUploadedFile(name, out.getvalue().encode("utf-8"), content_type="text/csv")


def upload(client, file, dry_run):
    return client.post(URL, {"file": file, "dry_run": "true" if dry_run else "false"})


HEADER = ["sku", "product_ref", "name", "category", "brand", "base_unit", "attributes",
          "barcode", "retail_price", "standard_cost"]  # fmt: skip


@pytest.fixture
def setup(org):
    Category.objects.create(organization=org, name="Tiles", slug="tiles")
    Brand.objects.create(organization=org, name="RAK Ceramics")


GOOD_ROWS = [
    HEADER,
    ["TL-1-W", "T1", "Wall tile 30x60", "tiles", "RAK Ceramics", "m2", "colour=White", "501", "32.5", "20"],  # noqa: E501
    ["TL-1-G", "T1", "", "", "", "", "colour=Grey", "502", "33", ""],
    ["CEM-SRC", "", "Sulphate resistant cement", "", "", "bag", "", "", "21.75", ""],
]  # fmt: skip


def test_dry_run_reports_without_saving(client_for, owner, setup):
    response = upload(client_for(owner), csv_file(GOOD_ROWS), dry_run=True)
    assert response.status_code == 200, response.json()
    report = response.json()
    assert report == {
        "dry_run": True, "saved": False, "rows": 3, "created_products": 2,
        "created_variants": 3, "updated_variants": 0, "errors": [],
    }  # fmt: skip
    assert not ProductVariant.objects.exists()


def test_import_creates_products_variants_and_barcodes(client_for, owner, setup):
    report = upload(client_for(owner), csv_file(GOOD_ROWS), dry_run=False).json()
    assert report["saved"] is True
    tile = Product.objects.get(name="Wall tile 30x60")
    assert tile.category.slug == "tiles" and tile.brand.name == "RAK Ceramics"
    assert sorted(tile.variants.values_list("sku", flat=True)) == ["TL-1-G", "TL-1-W"]
    grey = ProductVariant.objects.get(sku="TL-1-G")
    assert grey.attributes == {"colour": "Grey"}
    assert grey.retail_price == D("33")
    assert Barcode.objects.get(code="502").variant == grey
    assert ProductVariant.objects.get(sku="TL-1-W").standard_cost == D("20")
    assert AuditEvent.objects.filter(action="product.imported").count() == 1


def test_any_error_saves_nothing_and_lists_each_row(client_for, owner, setup, materials):
    rows = [
        HEADER,
        ["OK-1", "", "Fine product", "", "", "pc", "", "", "5", ""],
        ["", "", "No SKU", "", "", "pc", "", "", "5", ""],
        ["BAD-PRICE", "", "Bad price", "", "", "pc", "", "", "abc", ""],
        ["BAD-UNIT", "", "Bad unit", "", "", "parsec", "", "", "1", ""],
        ["BAD-CAT", "", "Bad cat", "nope", "", "pc", "", "", "1", ""],
        ["OK-1", "", "Duplicate", "", "", "pc", "", "", "1", ""],
        ["NEG", "", "Negative", "", "", "pc", "", "", "-1", ""],
        ["FRAC", "", "Too precise", "", "", "pc", "", "", "1.23456", ""],
        ["NO-NAME", "", "", "", "", "pc", "", "", "1", ""],
    ]
    report = upload(client_for(owner), csv_file(rows), dry_run=False).json()
    assert report["saved"] is False
    errors = {(e["row"], e["column"]) for e in report["errors"]}
    assert errors == {
        (3, "sku"), (4, "retail_price"), (5, "base_unit"), (6, "category"),
        (7, "sku"), (8, "retail_price"), (9, "retail_price"), (10, "name"),
    }  # fmt: skip
    assert not ProductVariant.objects.filter(sku="OK-1").exists()


def test_existing_sku_is_updated_not_duplicated(client_for, owner, materials):
    rows = [["sku", "retail_price", "name"], ["tile-6060-bg", "36.25", "Floor tile 60x60 Sand"]]
    report = upload(client_for(owner), csv_file(rows), dry_run=False).json()
    assert report["updated_variants"] == 1 and report["created_variants"] == 0
    tile = ProductVariant.objects.get(sku="TILE-6060-BG")
    assert tile.retail_price == D("36.25")
    assert tile.product.name == "Floor tile 60x60 Sand"


def test_barcode_owned_by_another_item_is_an_error(client_for, owner, org, materials):
    Barcode.objects.create(organization=org, variant=materials["tile"], code="777")
    rows = [["sku", "name", "base_unit", "barcode"], ["NEW-1", "New", "pc", "777"]]
    report = upload(client_for(owner), csv_file(rows), dry_run=False).json()
    assert report["errors"] == [
        {
            "row": 2,
            "column": "barcode",
            "message": "This barcode is already assigned to another item.",
        }
    ]


def test_cost_columns_need_view_cost(client_for, make_user, make_role):
    role = make_role("products.view", "products.create", "products.update", name="Importer")
    user = make_user("importer", (role, None))
    rows = [["sku", "name", "base_unit", "standard_cost"], ["C-1", "Item", "pc", "5"]]
    report = upload(client_for(user), csv_file(rows), dry_run=True).json()
    assert report["errors"][0]["message"] == "You are not allowed to set costs."


def test_import_needs_create_and_update(client_for, make_user, make_role):
    role = make_role("products.view", "products.create", name="Creator only")
    user = make_user("creator", (role, None))
    rows = [["sku", "name", "base_unit"], ["C-1", "Item", "pc"]]
    assert upload(client_for(user), csv_file(rows), dry_run=True).status_code == 403


def test_bad_files_are_rejected(client_for, owner):
    client = client_for(owner)
    pdf = SimpleUploadedFile("x.pdf", b"%PDF", content_type="application/pdf")
    assert "csv or .xlsx" in str(upload(client, pdf, True).json())
    unknown = csv_file([["sku", "colour_code"], ["A", "1"]])
    assert "Unknown columns: colour_code" in str(upload(client, unknown, True).json())


def test_export_csv_hides_costs_without_permission(client_for, owner, org, make_user, materials):
    response = client_for(owner).get("/api/v1/products/export/?file_type=csv&search=tile")
    assert response.status_code == 200
    assert response["Content-Disposition"] == 'attachment; filename="products.csv"'
    rows = list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"))))
    assert [r["sku"] for r in rows] == ["TILE-6060-BG"]
    assert rows[0]["standard_cost"] == "22.5000"

    from apps.access.models import Role

    cashier = make_user("c", (Role.objects.get(organization=org, name="Cashier"), None))
    plain = client_for(cashier).get("/api/v1/products/export/").content.decode("utf-8-sig")
    assert "standard_cost" not in plain.splitlines()[0]


def test_xlsx_export_round_trips_through_import(client_for, owner, materials):
    client = client_for(owner)
    exported = client.get("/api/v1/products/export/?file_type=xlsx")
    assert exported.status_code == 200
    sheet = load_workbook(io.BytesIO(exported.content)).worksheets[0]
    assert sheet.max_row == 1 + len(materials)
    file = SimpleUploadedFile("products.xlsx", exported.content)
    report = upload(client, file, dry_run=True).json()
    assert report["errors"] == []
    assert report["updated_variants"] == len(materials)


def test_export_neutralises_spreadsheet_formulas(client_for, owner, org, units):
    from conftest import make_item

    make_item(org, units, "EVIL-1", '=HYPERLINK("http://x")', "pc")
    text = client_for(owner).get("/api/v1/products/export/").content.decode("utf-8-sig")
    assert "'=HYPERLINK" in text
