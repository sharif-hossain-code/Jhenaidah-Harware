"""Sample stock, reorder rules and an open purchase order for local development.

Everything is posted through the real services, so the ledger, balances and
average costs are consistent. Runs once: it does nothing if stock already exists.
"""

from decimal import Decimal as D
from typing import Any

from apps.catalog.models import ProductVariant, UnitOfMeasure
from apps.organizations.models import Organization, StockLocation, Warehouse
from apps.suppliers.models import Supplier, SupplierContact

from .models import MovementType, ReorderRule, StockMovement
from .services import DocumentRef, MovementLine, post_movements

# sku, warehouse, location, opening quantity (base units), unit cost
OPENING = [
    ("CEM-OPC-50", "WH-CEN", "A-01", "400", "14.20"),
    ("CEM-OPC-50", "WH-DOH", "A-01", "60", "14.20"),
    ("RB-12-12M", "WH-CEN", "A-02", "5328", "2.55"),  # 50 bundles
    ("SND-WASHED", "WH-IND", "A-01", "40", "60.00"),
    ("TILE-6060-BG", "WH-DOH", "A-02", "43.2", "22.50"),  # 30 boxes
    ("PNT-EMU-WHT", "WH-DOH", "A-01", "75.708", "7.80"),  # 20 gallons
    ("CBL-2.5-RD", "WH-DOH", "A-01", "500", "1.85"),
    ("PIPE-PVC-110", "WH-IND", "A-02", "120", "9.40"),
    ("SCR-4X40", "WH-DOH", "A-01", "2000", "0.07"),
]
# sku, warehouse, minimum, reorder quantity
REORDER = [
    ("CEM-OPC-50", "WH-DOH", "80", "100"),  # below minimum: shows on the low-stock report
    ("TILE-6060-BG", "WH-DOH", "28.8", "43.2"),
    ("CBL-2.5-RD", "WH-DOH", "300", "500"),
    ("SND-WASHED", "WH-IND", "50", "20"),  # below minimum
]


def seed_sample_stock(org: Organization, warehouses: dict[str, Warehouse], user: Any) -> None:
    if StockMovement.objects.filter(organization=org).exists():
        return
    variants = {v.sku: v for v in ProductVariant.objects.filter(organization=org)
                .select_related("product")}  # fmt: skip
    lines = []
    for sku, wh, loc, qty, cost in OPENING:
        location = StockLocation.objects.get(warehouse=warehouses[wh], code=loc)
        lines.append(MovementLine(location, variants[sku], D(qty), MovementType.OPENING,
                                  unit_cost=D(cost), note="Opening stock"))  # fmt: skip
    post_movements(lines, user=user, document=DocumentRef("opening", "", "OPENING"))
    for sku, wh, minimum, reorder in REORDER:
        ReorderRule.objects.get_or_create(
            organization=org, warehouse=warehouses[wh], variant=variants[sku],
            defaults={"min_quantity": D(minimum), "reorder_quantity": D(reorder)},
        )  # fmt: skip

    supplier, _ = Supplier.objects.get_or_create(
        organization=org, code="QNC",
        defaults={"name": "Qatar National Cement Co.", "phone": "+974 4000 0000",
                  "payment_terms_days": 30},
    )  # fmt: skip
    SupplierContact.objects.get_or_create(
        supplier=supplier, name="Sales desk",
        defaults={"role": "Orders", "phone": "+974 4000 0001", "is_primary": True},
    )  # fmt: skip
    from apps.purchasing import services as purchasing

    bag = UnitOfMeasure.objects.get(organization=org, code="bag")
    order = purchasing.create_order(
        supplier=supplier, warehouse=warehouses["WH-CEN"], user=user,
        note="Monthly cement order",
        lines=[purchasing.OrderLineInput(variants["CEM-OPC-50"], bag, D("200"), D("14.20"))],
    )  # fmt: skip
    purchasing.submit_order(order, user=user)
