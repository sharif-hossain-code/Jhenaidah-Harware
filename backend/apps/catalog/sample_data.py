# ruff: noqa: E501  (data tables read better on one line)
"""Sample catalogue, customers and prices for local development (used by seed_dev_data)."""

from decimal import Decimal as D
from typing import Any

from apps.customers.models import Customer, CustomerGroup, CustomerType, PriceType
from apps.organizations.models import Branch, Organization
from apps.pricing.models import PriceList, PriceListLine
from apps.suppliers.models import Supplier, SupplierProduct

from .defaults import ensure_default_units
from .models import (
    Barcode,
    Brand,
    Category,
    Product,
    ProductSpecification,
    ProductVariant,
    UnitConversion,
    UnitOfMeasure,
)

CATEGORIES = [
    # slug, name, Arabic name, parent slug
    ("building", "Building materials", "مواد البناء", None),
    ("cement", "Cement", "إسمنت", "building"),
    ("steel", "Steel", "حديد", "building"),
    ("aggregates", "Sand and aggregates", "رمل وركام", "building"),
    ("finishes", "Finishes", "التشطيبات", None),
    ("tiles", "Tiles", "بلاط", "finishes"),
    ("paint", "Paint", "دهانات", "finishes"),
    ("electrical", "Electrical", "كهرباء", None),
    ("plumbing", "Plumbing", "سباكة", None),
    ("hardware", "Hardware", "عدد وأدوات", None),
]
BRANDS = ["Qatar National Cement", "Qatar Steel", "RAK Ceramics", "Jotun", "Ducab", "Cosmoplast"]

# sku, name, Arabic name, category, brand, base unit, {unit: factor}, retail, wholesale, minimum, cost, barcode
PRODUCTS: list[tuple[Any, ...]] = [
    ("CEM-OPC-50", "Portland cement 50 kg", "إسمنت بورتلاندي 50 كغ", "cement",
     "Qatar National Cement", "bag", {"t": "20"}, "18.50", "16.75", "16.00", "14.20", "6281000000011"),
    ("RB-12-12M", "Steel rebar 12 mm x 12 m", "حديد تسليح 12 مم", "steel", "Qatar Steel",
     "kg", {"pc": "10.656", "bundle": "106.56", "t": "1000"}, "3.20", "2.95", "2.85", "2.55", ""),
    ("SND-WASHED", "Washed sand", "رمل مغسول", "aggregates", None, "m3", {"t": "0.625"},
     "95.00", "85.00", "80.00", "60.00", ""),
    ("TILE-6060-BG", "Floor tile 60x60 Beige", "بلاط أرضيات 60×60 بيج", "tiles", "RAK Ceramics",
     "m2", {"box": "1.44"}, "35.00", "30.00", "28.00", "22.50", "6281000000028"),
    ("PNT-EMU-WHT", "Emulsion paint white", "دهان أبيض", "paint", "Jotun", "l",
     {"gal": "3.785412"}, "12.00", "10.50", "10.00", "7.80", "6281000000035"),
    ("CBL-2.5-RD", "Cable 2.5 mm² red", "كابل 2.5 مم² أحمر", "electrical", "Ducab", "m",
     {"roll": "100"}, "2.75", "2.40", "2.30", "1.85", "6281000000042"),
    ("PIPE-PVC-110", "PVC pipe 110 mm", "أنبوب بي في سي 110 مم", "plumbing", "Cosmoplast", "m",
     {"pc": "6"}, "14.00", "12.50", "12.00", "9.40", ""),
    ("SCR-4X40", "Wood screw 4x40", "برغي خشب 4×40", "hardware", None, "pc", {"box": "100"},
     "0.15", "0.12", "0.11", "0.07", "6281000000059"),
]  # fmt: skip


def seed_sample_catalog(org: Organization, branches: dict[str, Branch]) -> None:
    ensure_default_units(org)
    units = {u.code: u for u in UnitOfMeasure.objects.filter(organization=org)}
    categories: dict[str, Category] = {}
    for slug, name, name_ar, parent in CATEGORIES:
        categories[slug], _ = Category.objects.get_or_create(
            organization=org, slug=slug,
            defaults={"name": name, "name_ar": name_ar, "parent": categories.get(parent or "")},
        )  # fmt: skip
    brands = {name: Brand.objects.get_or_create(organization=org, name=name)[0] for name in BRANDS}
    variants: dict[str, ProductVariant] = {}
    for (sku, name, name_ar, category, brand, base, conversions, retail, wholesale, minimum,
         cost, barcode) in PRODUCTS:  # fmt: skip
        existing = ProductVariant.objects.filter(organization=org, sku=sku).first()
        if existing is not None:
            variants[sku] = existing
            continue
        product = Product.objects.create(
            organization=org, name=name, name_ar=name_ar, category=categories[category],
            brand=brands.get(brand or ""), base_unit=units[base],
        )  # fmt: skip
        for code, factor in conversions.items():
            UnitConversion.objects.create(product=product, unit=units[code], factor=D(factor))
        variants[sku] = ProductVariant.objects.create(
            organization=org, product=product, sku=sku, retail_price=D(retail),
            wholesale_price=D(wholesale), minimum_price=D(minimum), standard_cost=D(cost),
        )  # fmt: skip
        if barcode:
            Barcode.objects.create(organization=org, variant=variants[sku], code=barcode)
    tile = variants["TILE-6060-BG"]
    for i, (spec, value) in enumerate(
        [("Size", "60 x 60 cm"), ("Finish", "Matt"), ("Tiles per box", "4")]
    ):
        ProductSpecification.objects.get_or_create(
            product=tile.product, name=spec, defaults={"value": value, "sort_order": i}
        )

    contractors, _ = CustomerGroup.objects.get_or_create(
        organization=org, code="CONTR",
        defaults={"name": "Contractors", "price_type": PriceType.WHOLESALE},
    )  # fmt: skip
    al_noor, _ = Customer.objects.get_or_create(
        organization=org, code="C-0001",
        defaults={"name": "Al Noor Contracting", "customer_type": CustomerType.CONTRACTOR,
                  "group": contractors, "phone": "+974 5000 0001"},
    )  # fmt: skip
    Customer.objects.get_or_create(
        organization=org, code="C-0002", defaults={"name": "Walk-in account"}
    )

    def price_list(
        code: str, name: str, kind: str, lines: list[tuple[str, str, str, str]], **kw: Any
    ) -> None:
        pl, created = PriceList.objects.get_or_create(
            organization=org, code=code, defaults={"name": name, "kind": kind, **kw}
        )
        if not created:
            return
        for sku, unit, min_qty, price in lines:
            PriceListLine.objects.create(
                price_list=pl, variant=variants[sku], unit=units[unit],
                min_quantity=D(min_qty), price=D(price),
            )  # fmt: skip

    price_list("RETAIL", "Retail prices", "retail", [
        ("CEM-OPC-50", "bag", "0", "18.50"), ("CEM-OPC-50", "bag", "100", "17.75"),
        ("TILE-6060-BG", "m2", "0", "35.00"), ("TILE-6060-BG", "box", "0", "49.50"),
        ("CBL-2.5-RD", "roll", "0", "260.00"), ("SCR-4X40", "box", "0", "12.00"),
    ])  # fmt: skip
    price_list("WHOLESALE", "Wholesale prices", "wholesale", [
        ("CEM-OPC-50", "bag", "0", "16.75"), ("TILE-6060-BG", "m2", "0", "30.00"),
    ])  # fmt: skip
    price_list("CONTRACTORS", "Contractor prices", "customer_group", [
        ("CEM-OPC-50", "bag", "0", "16.25"), ("CEM-OPC-50", "bag", "500", "15.90"),
        ("RB-12-12M", "t", "0", "2900.00"),
    ], customer_group=contractors)  # fmt: skip
    price_list("C-0001", "Al Noor agreed prices", "customer", [
        ("TILE-6060-BG", "m2", "0", "28.50"),
    ], customer=al_noor)  # fmt: skip
    if "IND" in branches:
        price_list("IND-RETAIL", "Industrial Area retail", "retail", [
            ("SND-WASHED", "m3", "0", "90.00"),
        ], branch=branches["IND"], priority=10)  # fmt: skip

    supplier, _ = Supplier.objects.get_or_create(
        organization=org, code="RAK", defaults={"name": "RAK Ceramics Trading"}
    )
    SupplierProduct.objects.get_or_create(
        supplier=supplier, variant=tile,
        defaults={"supplier_sku": "RAK-6060-B", "purchase_unit": units["box"],
                  "purchase_unit_factor": D("1.44"), "last_cost": D("32.40"),
                  "lead_time_days": 14, "is_preferred": True},
    )  # fmt: skip
