"""The stock ledger: immutability, balances, negative stock, valuation, lots and serials."""

from decimal import Decimal as D

import pytest
from django.db import IntegrityError, connection, transaction

from apps.catalog.models import ProductType, Tracking
from apps.inventory import services
from apps.inventory.models import (
    Bucket,
    MovementType,
    SerialNumber,
    SerialStatus,
    StockBalance,
    StockMovement,
    VariantCost,
)
from apps.inventory.services import (
    InsufficientStock,
    MovementLine,
    StockError,
    default_location,
    post_movements,
    reconcile,
)

pytestmark = pytest.mark.django_db


def balance(variant, warehouse):
    return StockBalance.objects.get(variant=variant, location=default_location(warehouse))


def issue(variant, warehouse, qty, user, kind=MovementType.ADJUSTMENT_OUT, **kw):
    return post_movements(
        [MovementLine(default_location(warehouse), variant, -D(qty), kind, **kw)], user=user
    )[0]


# --- Immutability --------------------------------------------------------------------


def test_posted_movements_cannot_be_changed_or_deleted(materials, warehouse_a, stock_in):
    movement = stock_in(materials["cement"], warehouse_a, "10", "15")
    movement.note = "edited"
    with pytest.raises(PermissionError):
        movement.save()
    with pytest.raises(PermissionError):
        movement.delete()
    with pytest.raises(PermissionError):
        StockMovement.objects.filter(pk=movement.pk).update(note="x")
    with pytest.raises(PermissionError):
        StockMovement.objects.filter(pk=movement.pk).delete()


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE inventory_stockmovement SET quantity = 999 WHERE id = %s",
        "DELETE FROM inventory_stockmovement WHERE id = %s",
    ],
)
def test_database_refuses_raw_updates_and_deletes(sql, materials, warehouse_a, stock_in):
    movement = stock_in(materials["cement"], warehouse_a, "10", "15")
    with (
        pytest.raises(Exception, match="immutable"),
        transaction.atomic(),
        connection.cursor() as c,
    ):
        c.execute(sql, [movement.pk])
    assert StockMovement.objects.get(pk=movement.pk).quantity == D("10")


def test_balance_constraints_block_negative_stock_in_the_database(materials, warehouse_a, stock_in):
    stock_in(materials["cement"], warehouse_a, "5", "15")
    row = balance(materials["cement"], warehouse_a)
    with pytest.raises(IntegrityError), transaction.atomic():
        StockBalance.objects.filter(pk=row.pk).update(on_hand=-1)
    with pytest.raises(IntegrityError), transaction.atomic():
        StockBalance.objects.filter(pk=row.pk).update(reserved=6)


# --- Posting -------------------------------------------------------------------------


def test_every_change_is_a_movement_and_balances_reconcile(owner, org, materials, warehouse_a,
                                                           warehouse_b, stock_in):  # fmt: skip
    cement, tile = materials["cement"], materials["tile"]
    stock_in(cement, warehouse_a, "100", "15")
    stock_in(tile, warehouse_a, "57.6", "22.5")  # 40 boxes of 1.44 m²
    stock_in(cement, warehouse_b, "20", "16")
    issue(cement, warehouse_a, "30", owner)
    issue(tile, warehouse_a, "2.88", owner)
    post_movements(
        services.move_between_buckets(
            location=default_location(warehouse_a), variant=cement, quantity=D("4"),
            from_bucket=Bucket.ON_HAND, to_bucket=Bucket.DAMAGED,
            movement_type=MovementType.DAMAGE,
        ),
        user=owner,
    )  # fmt: skip
    row = balance(cement, warehouse_a)
    assert (row.on_hand, row.damaged) == (D("66"), D("4"))
    assert balance(tile, warehouse_a).on_hand == D("54.72")
    assert StockMovement.objects.count() == 7
    assert reconcile(org.id) == []


def test_negative_stock_is_refused_with_a_clear_error(owner, materials, warehouse_a, stock_in):
    stock_in(materials["cement"], warehouse_a, "5", "15")
    with pytest.raises(InsufficientStock) as err:
        issue(materials["cement"], warehouse_a, "6", owner)
    assert err.value.status_code == 409
    assert "Not enough CEM-OPC-50" in str(err.value.detail)
    assert balance(materials["cement"], warehouse_a).on_hand == D("5")
    assert StockMovement.objects.count() == 1


def test_a_failed_line_rolls_back_the_whole_posting(owner, org, materials, warehouse_a, stock_in):
    stock_in(materials["cement"], warehouse_a, "5", "15")
    stock_in(materials["sand"], warehouse_a, "2", "80")
    loc = default_location(warehouse_a)
    with pytest.raises(InsufficientStock):
        post_movements(
            [MovementLine(loc, materials["cement"], D("-5"), MovementType.ADJUSTMENT_OUT),
             MovementLine(loc, materials["sand"], D("-3"), MovementType.ADJUSTMENT_OUT)],
            user=owner,
        )  # fmt: skip
    assert balance(materials["cement"], warehouse_a).on_hand == D("5")
    assert StockMovement.objects.count() == 2
    assert reconcile(org.id) == []


def test_services_and_non_stocked_items_cannot_hold_stock(owner, materials, warehouse_a):
    product = materials["screw"].product
    product.product_type = ProductType.SERVICE
    product.save()
    with pytest.raises(StockError, match="not a stocked item"):
        post_movements(
            [MovementLine(default_location(warehouse_a), materials["screw"], D("1"),
                          MovementType.OPENING)],
            user=owner,
        )  # fmt: skip


def test_quantities_keep_four_decimal_places(owner, materials, warehouse_a):
    with pytest.raises(StockError, match="4 decimal places"):
        post_movements(
            [MovementLine(default_location(warehouse_a), materials["paint"], D("3.785412"),
                          MovementType.OPENING)],
            user=owner,
        )  # fmt: skip


# --- Valuation -----------------------------------------------------------------------


def test_weighted_average_cost_and_reproducible_valuation(owner, org, materials, warehouse_a,
                                                          warehouse_b, stock_in):  # fmt: skip
    cement = materials["cement"]
    stock_in(cement, warehouse_a, "100", "15")  # 1500
    stock_in(cement, warehouse_b, "50", "18")  # 900 → 150 @ 16
    cost = VariantCost.objects.get(variant=cement)
    assert (cost.quantity, cost.value, cost.average_cost) == (D("150"), D("2400"), D("16"))
    out = issue(cement, warehouse_a, "30", owner)
    assert (out.unit_cost, out.value) == (D("16"), D("-480"))
    stock_in(cement, warehouse_a, "30", "20")  # 1920 + 600 = 2520 / 150 = 16.8
    cost.refresh_from_db()
    assert cost.average_cost == D("16.8")
    # Issuing everything takes exactly the remaining value, never leaving cents behind.
    issue(cement, warehouse_a, "100", owner)
    issue(cement, warehouse_b, "50", owner)
    cost.refresh_from_db()
    assert (cost.quantity, cost.value) == (0, 0)
    # The cost record is the sum of the ledger.
    assert reconcile(org.id) == []


def test_reconcile_reports_a_tampered_balance(org, materials, warehouse_a, stock_in):
    stock_in(materials["cement"], warehouse_a, "10", "15")
    StockBalance.objects.filter(variant=materials["cement"]).update(on_hand=7)
    problems = reconcile(org.id)
    assert len(problems) == 1 and problems[0].expected == D("10") and problems[0].actual == D("7")


def test_reversal_posts_the_opposite_and_leaves_the_original(owner, org, materials, warehouse_a,
                                                             stock_in):  # fmt: skip
    original = stock_in(materials["cement"], warehouse_a, "10", "15")
    reversal = services.reverse_movement(original, user=owner, reason="Entered twice")
    assert reversal.quantity == D("-10") and reversal.reversal_of_id == original.pk
    assert StockMovement.objects.get(pk=original.pk).quantity == D("10")
    assert balance(materials["cement"], warehouse_a).on_hand == 0
    with pytest.raises(StockError, match="already been reversed"):
        services.reverse_movement(original, user=owner, reason="again")
    assert reconcile(org.id) == []


# --- Reservations --------------------------------------------------------------------


def test_reservations_reduce_available_and_cannot_oversell(owner, org, materials, warehouse_a,
                                                           stock_in):  # fmt: skip
    cement = materials["cement"]
    stock_in(cement, warehouse_a, "10", "15")
    loc = default_location(warehouse_a)
    first = services.reserve(location=loc, variant=cement, quantity=D("6"), reference="SO-1",
                             user=owner)  # fmt: skip
    assert balance(cement, warehouse_a).available == D("4")
    with pytest.raises(InsufficientStock, match="Only 4.0000"):
        services.reserve(location=loc, variant=cement, quantity=D("5"), reference="SO-2",
                         user=owner)  # fmt: skip
    with pytest.raises(InsufficientStock, match="reserved"):
        issue(cement, warehouse_a, "5", owner)
    services.release(first, user=owner)
    assert balance(cement, warehouse_a).available == D("10")
    with pytest.raises(StockError, match="no longer active"):
        services.release(first, user=owner)
    assert reconcile(org.id) == []


# --- Lots and serial numbers ---------------------------------------------------------


def test_lot_tracked_items_need_a_lot(owner, materials, warehouse_a, stock_in):
    paint = materials["paint"]
    paint.product.tracking = Tracking.LOT
    paint.product.save()
    with pytest.raises(StockError, match="lot number"):
        stock_in(paint, warehouse_a, "20", "10")
    lot = services.resolve_lot(paint, "B-2401", create=True)
    stock_in(paint, warehouse_a, "20", "10", lot=lot)
    assert StockBalance.objects.get(variant=paint, lot=lot).on_hand == D("20")
    with pytest.raises(StockError, match="no lot"):
        services.resolve_lot(paint, "UNKNOWN", create=False)


def test_serial_numbers_follow_the_stock(owner, materials, warehouse_a, warehouse_b, stock_in):
    drill = materials["screw"]  # stands in for a serialised power tool
    drill.product.tracking = Tracking.SERIAL
    drill.product.save()
    with pytest.raises(StockError, match="serial number"):
        stock_in(drill, warehouse_a, "2", "150")
    stock_in(drill, warehouse_a, "2", "150", serials=["sn-1", "SN-2"])
    assert set(SerialNumber.objects.values_list("serial", "status")) == {
        ("SN-1", SerialStatus.IN_STOCK), ("SN-2", SerialStatus.IN_STOCK),
    }  # fmt: skip
    with pytest.raises(StockError, match="already in stock"):
        stock_in(drill, warehouse_b, "1", "150", serials=["SN-1"])
    stock_in(drill, warehouse_b, "1", "150", serials=["SN-3"])
    with pytest.raises(StockError, match="not in stock at WB/MAIN"):
        issue(drill, warehouse_b, "1", owner, serials=["SN-1"])
    issue(drill, warehouse_a, "1", owner, kind=MovementType.SUPPLIER_RETURN, serials=["SN-1"])
    assert SerialNumber.objects.get(serial="SN-1").status == SerialStatus.RETURNED
    with pytest.raises(StockError, match="whole numbers"):
        stock_in(drill, warehouse_a, "0.5", "150", serials=["SN-4"])


def test_tracking_is_fixed_once_stock_moves(client_for, owner, materials, warehouse_a, stock_in):
    url = f"/api/v1/products/{materials['paint'].product_id}/"
    assert client_for(owner).patch(url, {"tracking": "lot"}, format="json").status_code == 200
    client_for(owner).patch(url, {"tracking": "none"}, format="json")
    stock_in(materials["paint"], warehouse_a, "10", "7")
    response = client_for(owner).patch(url, {"tracking": "lot"}, format="json")
    assert response.status_code == 400
