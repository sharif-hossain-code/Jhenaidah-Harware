"""Procurement workflows at the service level, including the Phase 3 gate:
purchase order → goods receipt → stock balance."""

from datetime import date
from decimal import Decimal as D

import pytest

from apps.inventory.models import MovementType, StockBalance, StockMovement, VariantCost
from apps.inventory.services import InsufficientStock, reconcile
from apps.purchasing import services
from apps.purchasing.models import InvoiceStatus, OrderStatus, RequestStatus
from apps.purchasing.services import PurchasingError
from apps.suppliers.models import Supplier, SupplierProduct

pytestmark = pytest.mark.django_db


@pytest.fixture
def supplier(org):
    return Supplier.objects.create(organization=org, code="QNC", name="Qatar National Cement")


@pytest.fixture
def buyer(make_user, role, warehouse_a):
    return make_user("buyer", (role("Procurement Officer"), warehouse_a))


def order_for(buyer, supplier, warehouse, *lines, **kwargs):
    return services.create_order(
        supplier=supplier, warehouse=warehouse, user=buyer,
        lines=[services.OrderLineInput(*line) for line in lines], **kwargs,
    )  # fmt: skip


def test_gate_purchase_order_to_goods_receipt_to_stock(owner, buyer, org, supplier, units,
                                                       materials, warehouse_a):  # fmt: skip
    cement, tile = materials["cement"], materials["tile"]
    order = order_for(
        buyer, supplier, warehouse_a,
        (cement, units["bag"], D("200"), D("14.50")),
        (tile, units["box"], D("50"), D("30.00"), D("10")),  # 10 % off → 27.00 a box
    )  # fmt: skip
    assert order.number == "PO-000001"
    assert services.order_total(order) == D("4250.00")  # 2900 + 1350
    services.submit_order(order, user=buyer)
    order.refresh_from_db()
    assert order.status == OrderStatus.APPROVED and order.auto_approved  # under 5000
    lines = {ln.variant_id: ln for ln in order.lines.all()}

    # First delivery: 120 bags and 20 boxes, 2 boxes broken, 70 QAR freight.
    receipt = services.receive_goods(
        order, user=buyer, freight=D("70"),
        lines=[
            services.ReceiptLineInput(lines[cement.pk].pk, D("120")),
            services.ReceiptLineInput(lines[tile.pk].pk, D("18"), D("2"), "Broken in transit"),
        ],
    )  # fmt: skip
    assert receipt.number == "GRN-000001"
    order.refresh_from_db()
    assert order.status == OrderStatus.PARTIALLY_RECEIVED
    cement_row = StockBalance.objects.get(variant=cement, warehouse=warehouse_a)
    tile_row = StockBalance.objects.get(variant=tile, warehouse=warehouse_a)
    assert cement_row.on_hand == D("120")
    assert tile_row.on_hand == D("25.92")  # 18 boxes × 1.44 m², rejected boxes excluded
    # Landed cost: freight split by value (1740 : 486), so cement carries 54.7170.
    grn = {ln.order_line.variant_id: ln for ln in receipt.lines.all()}
    assert grn[cement.pk].value == D("1794.7170")
    assert grn[tile.pk].value == D("486") + D("70") - D("54.7170")
    assert grn[cement.pk].landed_unit_cost == D("14.9560")
    movements = StockMovement.objects.filter(document_id=str(receipt.pk))
    assert {m.movement_type for m in movements} == {MovementType.PURCHASE_RECEIPT}
    assert sum(m.value for m in movements) == D("2296")  # goods 2226 + freight 70

    # Second delivery completes the order; over-receipt is refused.
    with pytest.raises(PurchasingError, match="only 80.0000 bag is outstanding"):
        services.receive_goods(
            order, user=buyer, lines=[services.ReceiptLineInput(lines[cement.pk].pk, D("81"))]
        )
    services.receive_goods(
        order, user=buyer,
        lines=[services.ReceiptLineInput(lines[cement.pk].pk, D("80")),
               services.ReceiptLineInput(lines[tile.pk].pk, D("32"))],
    )  # fmt: skip
    order.refresh_from_db()
    assert order.status == OrderStatus.RECEIVED
    assert StockBalance.objects.get(variant=cement, warehouse=warehouse_a).on_hand == D("200")
    assert VariantCost.objects.get(variant=cement).quantity == D("200")
    assert reconcile(org.id) == []


def test_orders_above_the_threshold_need_another_person(owner, buyer, supplier, units,
                                                        materials, warehouse_a):  # fmt: skip
    order = order_for(buyer, supplier, warehouse_a,
                      (materials["cement"], units["bag"], D("1000"), D("14.50")))  # fmt: skip
    services.submit_order(order, user=buyer)
    order.refresh_from_db()
    assert order.status == OrderStatus.PENDING_APPROVAL
    with pytest.raises(PurchasingError, match="approved orders|not allowed now"):
        services.receive_goods(order, user=buyer, lines=[])
    with pytest.raises(PurchasingError, match="Another person"):
        services.decide_order(order, user=buyer, approve=True)
    services.decide_order(order, user=owner, approve=True)
    order.refresh_from_db()
    assert order.status == OrderStatus.APPROVED and order.approved_by == owner


def test_units_must_be_purchasable_and_quantities_exact(buyer, supplier, units, materials,
                                                        warehouse_a):  # fmt: skip
    with pytest.raises(PurchasingError, match="cannot be measured in box"):
        order_for(buyer, supplier, warehouse_a,
                  (materials["cement"], units["box"], D("1"), D("1")))  # fmt: skip
    with pytest.raises(PurchasingError, match="whole numbers"):
        order_for(buyer, supplier, warehouse_a,
                  (materials["cement"], units["bag"], D("1.5"), D("1")))  # fmt: skip


def test_short_close_and_cancel(owner, buyer, supplier, units, materials, warehouse_a):
    order = order_for(buyer, supplier, warehouse_a,
                      (materials["cement"], units["bag"], D("10"), D("14.50")))  # fmt: skip
    services.submit_order(order, user=buyer)
    line = order.lines.get()
    services.receive_goods(order, user=buyer,
                           lines=[services.ReceiptLineInput(line.pk, D("4"))])  # fmt: skip
    with pytest.raises(PurchasingError, match="not allowed now"):
        services.cancel_order(order, user=buyer)
    services.close_order(order, user=owner)
    order.refresh_from_db()
    line.refresh_from_db()
    assert order.status == OrderStatus.CLOSED and line.outstanding_quantity == 0


def test_three_way_match(owner, buyer, org, supplier, units, materials, warehouse_a):
    order = order_for(buyer, supplier, warehouse_a,
                      (materials["cement"], units["bag"], D("100"), D("14.50")))  # fmt: skip
    services.submit_order(order, user=buyer)
    line = order.lines.get()
    services.receive_goods(order, user=buyer, lines=[services.ReceiptLineInput(line.pk, D("60"))])
    matched = services.record_invoice(
        order, supplier_invoice_number="inv-77", invoice_date=date(2026, 12, 1), user=buyer,
        lines=[services.InvoiceLineInput(line.pk, D("60"), D("14.60"))],  # within 2 %
    )  # fmt: skip
    assert matched.status == InvoiceStatus.MATCHED and matched.total == D("876.00")
    with pytest.raises(PurchasingError, match="already recorded"):
        services.record_invoice(
            order, supplier_invoice_number="INV-77", invoice_date=date(2026, 12, 1), user=buyer,
            lines=[services.InvoiceLineInput(line.pk, D("1"), D("14.50"))],
        )  # fmt: skip
    mismatch = services.record_invoice(
        order, supplier_invoice_number="INV-78", invoice_date=date(2026, 12, 2), user=buyer,
        lines=[services.InvoiceLineInput(line.pk, D("10"), D("16.00"))],
    )  # fmt: skip
    assert mismatch.status == InvoiceStatus.MISMATCH
    assert {m["kind"] for m in mismatch.mismatches} == {"quantity", "price"}
    with pytest.raises(PurchasingError, match="Another person"):
        services.accept_invoice(mismatch, user=buyer)
    services.accept_invoice(mismatch, user=owner)
    mismatch.refresh_from_db()
    assert mismatch.status == InvoiceStatus.ACCEPTED


def test_supplier_return_takes_stock_out_at_average_cost(buyer, org, supplier, materials,
                                                         warehouse_a, stock_in):  # fmt: skip
    stock_in(materials["cement"], warehouse_a, "10", "15")
    doc = services.return_to_supplier(
        supplier=supplier, warehouse=warehouse_a, reason="Hardened bags", user=buyer,
        lines=[services.ReturnLineInput(materials["cement"], D("4"))],
    )  # fmt: skip
    line = doc.lines.get()
    assert (line.unit_cost, line.value) == (D("15"), D("60"))
    assert StockBalance.objects.get(variant=materials["cement"]).on_hand == D("6")
    with pytest.raises(InsufficientStock):
        services.return_to_supplier(
            supplier=supplier, warehouse=warehouse_a, reason="Too many", user=buyer,
            lines=[services.ReturnLineInput(materials["cement"], D("7"))],
        )  # fmt: skip
    assert reconcile(org.id) == []


def test_request_approval_and_conversion_uses_supplier_pack(owner, buyer, supplier, units,
                                                            materials, warehouse_a):  # fmt: skip
    SupplierProduct.objects.create(supplier=supplier, variant=materials["tile"],
                                   purchase_unit=units["box"], purchase_unit_factor=D("1.44"),
                                   last_cost=D("28"))  # fmt: skip
    request = services.create_request(
        warehouse=warehouse_a, user=buyer,
        lines=[services.RequestLineInput(materials["tile"], D("14.4"))],
    )  # fmt: skip
    services.submit_request(request, user=buyer)
    with pytest.raises(PurchasingError, match="Another person"):
        services.decide_request(request, user=buyer, approve=True)
    services.decide_request(request, user=owner, approve=True)
    order = services.convert_request(request, supplier=supplier, user=buyer)
    request.refresh_from_db()
    assert request.status == RequestStatus.ORDERED and request.purchase_order == order
    line = order.lines.get()
    assert (line.unit.code, line.quantity, line.unit_price) == ("box", D("10"), D("28"))
