"""Transfers, adjustments and stocktakes at the service level."""

from decimal import Decimal as D

import pytest

from apps.inventory import documents
from apps.inventory.models import (
    AdjustmentStatus,
    MovementType,
    StockBalance,
    StockMovement,
    StocktakeStatus,
    TransferStatus,
    VariantCost,
)
from apps.inventory.services import StockError, default_location, reconcile

pytestmark = pytest.mark.django_db


def on_hand(variant, warehouse):
    row = StockBalance.objects.filter(variant=variant, warehouse=warehouse).first()
    return row.on_hand if row else D(0)


def test_transfer_with_partial_receipts(owner, org, materials, warehouse_a, warehouse_b, stock_in):
    cement, tile = materials["cement"], materials["tile"]
    stock_in(cement, warehouse_a, "100", "15")
    stock_in(tile, warehouse_a, "14.4", "22.5")
    transfer = documents.create_transfer(
        from_warehouse=warehouse_a, to_warehouse=warehouse_b, user=owner,
        lines=[documents.TransferLineInput(cement, D("40")),
               documents.TransferLineInput(tile, D("7.2"))],
    )  # fmt: skip
    assert transfer.number == "TRF-000001"
    with pytest.raises(StockError, match="draft"):
        documents.dispatch_transfer(transfer, user=owner)
    documents.approve_transfer(transfer, user=owner)
    documents.dispatch_transfer(transfer, user=owner)
    assert on_hand(cement, warehouse_a) == D("60")
    lines = {ln.variant_id: ln for ln in transfer.lines.all()}
    assert lines[cement.pk].in_transit == D("40") and lines[cement.pk].unit_cost == D("15")

    documents.receive_transfer(
        transfer, user=owner,
        receipts=[documents.ReceiptInput(lines[cement.pk].pk, D("25"))],
    )  # fmt: skip
    transfer.refresh_from_db()
    assert transfer.status == TransferStatus.PARTIALLY_RECEIVED
    assert on_hand(cement, warehouse_b) == D("25")
    with pytest.raises(StockError, match="receive between 0 and 15"):
        documents.receive_transfer(
            transfer, user=owner, receipts=[documents.ReceiptInput(lines[cement.pk].pk, D("16"))]
        )
    documents.receive_transfer(
        transfer, user=owner,
        receipts=[documents.ReceiptInput(lines[cement.pk].pk, D("15")),
                  documents.ReceiptInput(lines[tile.pk].pk, D("7.2"))],
    )  # fmt: skip
    transfer.refresh_from_db()
    assert transfer.status == TransferStatus.RECEIVED
    assert on_hand(cement, warehouse_b) == D("40") and on_hand(tile, warehouse_b) == D("7.2")
    # In transit stock leaves the valuation and comes back at the dispatch cost.
    assert VariantCost.objects.get(variant=cement).value == D("1500")
    assert reconcile(org.id) == []


def test_transfer_dispatch_checks_stock(owner, materials, warehouse_a, warehouse_b, stock_in):
    stock_in(materials["cement"], warehouse_a, "5", "15")
    transfer = documents.create_transfer(
        from_warehouse=warehouse_a, to_warehouse=warehouse_b, user=owner,
        lines=[documents.TransferLineInput(materials["cement"], D("6"))],
    )  # fmt: skip
    documents.approve_transfer(transfer, user=owner)
    with pytest.raises(StockError, match="Not enough"):
        documents.dispatch_transfer(transfer, user=owner)
    transfer.refresh_from_db()
    assert transfer.status == TransferStatus.APPROVED
    documents.cancel_transfer(transfer, user=owner)
    with pytest.raises(StockError, match="same|different"):
        documents.create_transfer(from_warehouse=warehouse_a, to_warehouse=warehouse_a,
                                  user=owner, lines=[])  # fmt: skip


def test_adjustments_need_a_second_person(owner, make_user, role, org, materials, warehouse_a,
                                          stock_in):  # fmt: skip
    supervisor = make_user("sup", (role("Warehouse Supervisor"), warehouse_a))
    stock_in(materials["cement"], warehouse_a, "10", "15")
    adjustment = documents.create_adjustment(
        warehouse=warehouse_a, reason="theft_loss", user=supervisor,
        lines=[documents.AdjustmentLineInput(materials["cement"], D("-3"))],
    )  # fmt: skip
    documents.submit_adjustment(adjustment, user=supervisor)
    with pytest.raises(StockError, match="Another person"):
        documents.decide_adjustment(adjustment, user=supervisor, approve=True)
    documents.decide_adjustment(adjustment, user=owner, approve=True)
    adjustment.refresh_from_db()
    assert adjustment.status == AdjustmentStatus.POSTED
    assert on_hand(materials["cement"], warehouse_a) == D("7")
    movement = StockMovement.objects.get(document_id=str(adjustment.pk))
    assert movement.movement_type == MovementType.ADJUSTMENT_OUT
    assert movement.document_number == adjustment.number
    with pytest.raises(StockError, match="sign|negative"):
        documents.create_adjustment(
            warehouse=warehouse_a, reason="theft_loss", user=supervisor,
            lines=[documents.AdjustmentLineInput(materials["cement"], D("3"))],
        )  # fmt: skip
    assert reconcile(org.id) == []


def test_damage_then_write_off_keeps_value_until_written_off(
    owner, make_user, role, org, materials, warehouse_a, stock_in
):
    clerk = make_user("clerk", (role("Warehouse Supervisor"), warehouse_a))
    tile = materials["tile"]
    stock_in(tile, warehouse_a, "14.4", "22.5")  # 324.00
    damage = documents.create_adjustment(
        warehouse=warehouse_a, reason="damage", user=clerk,
        lines=[documents.AdjustmentLineInput(tile, D("1.44"))],
    )  # fmt: skip
    documents.submit_adjustment(damage, user=clerk)
    documents.decide_adjustment(damage, user=owner, approve=True)
    row = StockBalance.objects.get(variant=tile, warehouse=warehouse_a)
    assert (row.on_hand, row.damaged) == (D("12.96"), D("1.44"))
    assert VariantCost.objects.get(variant=tile).value == D("324")
    write_off = documents.create_adjustment(
        warehouse=warehouse_a, reason="write_off", user=clerk,
        lines=[documents.AdjustmentLineInput(tile, D("1.44"))],
    )  # fmt: skip
    documents.submit_adjustment(write_off, user=clerk)
    documents.decide_adjustment(write_off, user=owner, approve=True)
    assert VariantCost.objects.get(variant=tile).value == D("291.6")
    assert reconcile(org.id) == []


def test_stocktake_posts_counted_minus_expected(owner, org, materials, warehouse_a, stock_in):
    cement, sand = materials["cement"], materials["sand"]
    stock_in(cement, warehouse_a, "50", "15")
    stock_in(sand, warehouse_a, "10", "80")
    count = documents.start_stocktake(warehouse=warehouse_a, user=owner)
    lines = {ln.variant_id: ln for ln in count.lines.all()}
    assert lines[cement.pk].expected_quantity == D("50")
    documents.record_counts(count, {str(lines[cement.pk].pk): D("48")})
    with pytest.raises(StockError, match="needs a count"):
        documents.post_stocktake(count, user=owner)
    documents.record_counts(count, {str(lines[sand.pk].pk): D("10.5")})
    documents.add_stocktake_line(count, variant=materials["pipe"], counted_quantity=D("12"))
    documents.post_stocktake(count, user=owner)
    count.refresh_from_db()
    assert count.status == StocktakeStatus.POSTED
    assert on_hand(cement, warehouse_a) == D("48")
    assert on_hand(sand, warehouse_a) == D("10.5")
    assert on_hand(materials["pipe"], warehouse_a) == D("12")
    kinds = set(StockMovement.objects.filter(document_type="stocktake")
                .values_list("movement_type", flat=True))  # fmt: skip
    assert kinds == {MovementType.STOCKTAKE_GAIN, MovementType.STOCKTAKE_LOSS}
    assert reconcile(org.id) == []
    assert default_location(warehouse_a).code == "MAIN"
