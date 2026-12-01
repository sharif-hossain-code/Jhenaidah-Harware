"""Phase 4 acceptance: sell, take payment, issue stock exactly once, split payments,
discount permissions and duplicate checkout requests."""

from decimal import Decimal as D

import pytest

from apps.audit.models import AuditEvent
from apps.inventory.models import StockBalance, StockMovement
from apps.inventory.services import default_location, reconcile
from apps.sales.models import Sale, SalePayment

from .helpers import approval, cash, checkout, key, line

pytestmark = pytest.mark.django_db


def on_hand(variant, warehouse):
    return sum(b.on_hand for b in StockBalance.objects.filter(variant=variant, warehouse=warehouse))


def test_cashier_sells_and_stock_is_issued_once(
    org, cashier, register_a, warehouse_a, materials, stock_in, till, units
):
    cement, tile = materials["cement"], materials["tile"]
    stock_in(cement, warehouse_a, "40", "14.00")
    stock_in(tile, warehouse_a, "14.40", "22.50")
    client, session = till(cashier, register_a)

    # 3 bags at 18.50 and 2 boxes of tiles (2.88 m2 at 35.00) = 55.50 + 100.80 = 156.30
    r = checkout(
        client,
        session,
        [
            line(cement, "3"),
            line(tile, "2", unit=str(units["box"].pk)),
        ],
        [cash("156.30", "200.00")],
        expected_total="156.30",
    )
    assert r.status_code == 201, r.content
    sale = r.json()
    assert sale["number"] == "INV-A-000001"
    assert sale["status"] == "completed"
    assert sale["total"] == "156.30" and sale["paid_total"] == "156.30"
    assert sale["change_given"] == "43.70"
    assert sale["customer"] is None and sale["price_type"] == "retail"  # walk-in
    tile_line = sale["lines"][1]
    assert tile_line["unit_code"] == "box" and tile_line["base_quantity"] == "2.8800"
    assert "cost_value" not in tile_line  # cashiers do not see costs

    assert on_hand(cement, warehouse_a) == D("37")
    assert on_hand(tile, warehouse_a) == D("11.52")
    moves = StockMovement.objects.filter(document_type="sale", document_id=sale["id"])
    assert sorted(m.quantity for m in moves) == [D("-3"), D("-2.88")]
    assert reconcile(org.id) == []
    assert AuditEvent.objects.filter(action="sale.completed", entity_id=sale["id"]).exists()


def test_duplicate_checkout_returns_the_same_sale(
    cashier, register_a, warehouse_a, materials, stock_in, till
):
    cement = materials["cement"]
    stock_in(cement, warehouse_a, "10")
    client, session = till(cashier, register_a)
    k = key()
    first = checkout(client, session, [line(cement, "2")], [cash("37.00")], idempotency_key=k)
    again = checkout(client, session, [line(cement, "2")], [cash("37.00")], idempotency_key=k)
    assert first.status_code == 201 and again.status_code == 200
    assert first.json()["id"] == again.json()["id"]
    assert Sale.objects.count() == 1 and SalePayment.objects.count() == 1
    assert StockMovement.objects.filter(document_type="sale").count() == 1
    assert on_hand(cement, warehouse_a) == D("8")

    # The same key with a different cart is refused rather than silently ignored.
    other = checkout(client, session, [line(cement, "3")], [cash("55.50")], idempotency_key=k)
    assert other.status_code == 409
    assert other.json()["error"]["code"] == "idempotency_key_reused"


def test_split_payments_must_add_up(cashier, register_a, warehouse_a, materials, stock_in, till):
    cement = materials["cement"]
    stock_in(cement, warehouse_a, "10")
    client, session = till(cashier, register_a)
    cart = [line(cement, "4")]  # 74.00

    short = checkout(
        client,
        session,
        cart,
        [cash("30.00"), {"method": "card", "amount": "40.00", "reference": "AUTH1"}],
    )
    assert short.status_code == 400 and short.json()["error"]["code"] == "payment_mismatch"
    no_ref = checkout(client, session, cart, [cash("34.00"), {"method": "card", "amount": "40.00"}])
    assert no_ref.json()["error"]["code"] == "reference_required"
    card_over = checkout(
        client,
        session,
        cart,
        [{"method": "card", "amount": "74.00", "tendered": "80.00", "reference": "A"}],
    )
    assert card_over.json()["error"]["code"] == "invalid_payment"
    assert on_hand(cement, warehouse_a) == D("10")  # nothing was posted

    ok = checkout(
        client,
        session,
        cart,
        [
            cash("24.00", "50.00"),
            {"method": "card", "amount": "40.00", "reference": "AUTH-778"},
            {"method": "bank_transfer", "amount": "10.00", "reference": "TRX-1"},
        ],
    )
    assert ok.status_code == 201, ok.content
    payments = ok.json()["payments"]
    assert sum(D(p["amount"]) for p in payments) == D("74.00")
    assert [p["change"] for p in payments] == ["26.00", "0.00", "0.00"]


def test_discount_needs_permission_or_a_managers_approval(
    cashier,
    cashier2,
    manager,
    branch_a,
    register_a,
    register_a2,
    warehouse_a,
    materials,
    stock_in,
    till,
):
    cement = materials["cement"]
    stock_in(cement, warehouse_a, "20")
    client, session = till(cashier, register_a)
    cart = [line(cement, "10", discount_percent="10")]  # 185.00 - 18.50

    q = client.post(
        "/api/v1/sales/quote/", {"session": session["id"], "lines": cart}, format="json"
    ).json()
    assert q["needs_approval"] is True and q["total"] == "166.50"

    refused = checkout(client, session, cart, [cash("166.50")])
    assert refused.status_code == 403
    assert refused.json()["error"]["code"] == "price_override_denied"
    assert AuditEvent.objects.filter(action="pricing.override_rejected").count() == 1

    wrong = approval(client, branch_a, "sales.discount", "manager", password="nope")
    assert wrong.status_code == 403
    not_a_manager = approval(client, branch_a, "sales.discount", "cashier2")
    assert not_a_manager.status_code == 403
    assert AuditEvent.objects.filter(action="pos.approval_refused").count() == 2

    token = approval(client, branch_a, "sales.discount", "manager").json()["token"]
    ok = checkout(client, session, cart, [cash("166.50")], approval=token)
    assert ok.status_code == 201, ok.content
    sale = ok.json()
    assert sale["discount_total"] == "18.50" and sale["discount_approved_by"] == "manager"
    assert AuditEvent.objects.filter(action="pos.approval_granted").count() == 1

    # Retrying the same request is answered from the first sale.
    k = key()
    token = approval(client, branch_a, "sales.discount", "manager").json()["token"]
    sale = checkout(client, session, cart, [cash("166.50")], approval=token, idempotency_key=k)
    retry = checkout(client, session, cart, [cash("166.50")], approval=token, idempotency_key=k)
    assert (sale.status_code, retry.status_code) == (201, 200)

    # Otherwise a token works once, and only for the cashier it was given to.
    reused = checkout(client, session, cart, [cash("166.50")], approval=token)
    assert reused.status_code == 403 and reused.json()["error"]["code"] == "approval_invalid"
    token = approval(client, branch_a, "sales.discount", "manager").json()["token"]
    other_client, other_session = till(cashier2, register_a2)
    stolen = checkout(other_client, other_session, cart, [cash("166.50")], approval=token)
    assert stolen.status_code == 403 and stolen.json()["error"]["code"] == "approval_invalid"


def test_prices_are_resolved_on_the_server(
    cashier, register_a, warehouse_a, materials, stock_in, till
):
    cement = materials["cement"]
    stock_in(cement, warehouse_a, "10")
    client, session = till(cashier, register_a)
    r = checkout(client, session, [line(cement, "1")], [cash("18.50")], expected_total="10.00")
    assert r.status_code == 409 and r.json()["error"]["code"] == "price_changed"
    # Paying less than the server's total is refused too.
    r = checkout(client, session, [line(cement, "1")], [cash("10.00")])
    assert r.json()["error"]["code"] == "payment_mismatch"


def test_cannot_sell_more_than_is_available(
    cashier, register_a, warehouse_a, materials, stock_in, till
):
    cement = materials["cement"]
    stock_in(cement, warehouse_a, "2")
    client, session = till(cashier, register_a)
    r = checkout(client, session, [line(cement, "3")], [cash("55.50")])
    assert r.status_code == 409 and r.json()["error"]["code"] == "insufficient_stock"
    assert Sale.objects.count() == 0


def test_lots_are_sold_earliest_expiry_first(
    org, cashier, register_a, warehouse_a, materials, stock_in, till
):
    import datetime

    from apps.catalog.models import Tracking
    from apps.inventory.models import Lot

    paint = materials["paint"]
    paint.product.tracking = Tracking.LOT
    paint.product.save()
    late = Lot.objects.create(
        organization=org, variant=paint, lot_number="L-LATE", expiry_date=datetime.date(2028, 1, 1)
    )
    soon = Lot.objects.create(
        organization=org, variant=paint, lot_number="L-SOON", expiry_date=datetime.date(2027, 1, 1)
    )
    stock_in(paint, warehouse_a, "5", "8", lot=late)
    stock_in(paint, warehouse_a, "3", "7", lot=soon)
    client, session = till(cashier, register_a)
    r = checkout(client, session, [line(paint, "4")], [cash("48.00")])
    assert r.status_code == 201, r.content
    loc = default_location(warehouse_a)
    assert StockBalance.objects.get(location=loc, variant=paint, lot=soon).on_hand == 0
    assert StockBalance.objects.get(location=loc, variant=paint, lot=late).on_hand == 4


def test_serial_items_need_their_serials(
    org, cashier, register_a, warehouse_a, materials, stock_in, till
):
    from apps.catalog.models import Tracking
    from apps.inventory.models import SerialNumber

    screw = materials["screw"]
    screw.product.tracking = Tracking.SERIAL
    screw.product.save()
    stock_in(screw, warehouse_a, "2", "1", serials=["SN-1", "SN-2"])
    client, session = till(cashier, register_a)
    missing = checkout(client, session, [line(screw, "1")], [cash("0.15")])
    assert missing.json()["error"]["code"] == "serials_required"
    wrong = checkout(client, session, [line(screw, "1", serials=["SN-9"])], [cash("0.15")])
    assert wrong.json()["error"]["code"] == "serial_not_in_stock"
    ok = checkout(client, session, [line(screw, "1", serials=["sn-2"])], [cash("0.15")])
    assert ok.status_code == 201, ok.content
    assert ok.json()["lines"][0]["serials"] == ["SN-2"]
    assert SerialNumber.objects.get(serial="SN-2").status == "issued"


def test_only_the_sessions_cashier_sells_on_it(
    cashier, cashier2, cashier_b, register_a, warehouse_a, materials, stock_in, till, client_for
):
    cement = materials["cement"]
    stock_in(cement, warehouse_a, "10")
    _, session = till(cashier, register_a)
    other = checkout(client_for(cashier2), session, [line(cement)], [cash("18.50")])
    assert other.status_code == 400 and other.json()["error"]["code"] == "not_your_session"
    # A cashier of another branch cannot even name the session's branch.
    foreign = checkout(client_for(cashier_b), session, [line(cement)], [cash("18.50")])
    assert foreign.status_code == 403
    assert Sale.objects.count() == 0


def test_customer_prices_and_walk_in_details(
    org, cashier, register_a, warehouse_a, materials, stock_in, till
):
    from apps.customers.models import Customer

    tile = materials["tile"]
    stock_in(tile, warehouse_a, "10")
    trade = Customer.objects.create(
        organization=org,
        code="C-1",
        name="Al Noor Contracting",
        customer_type="contractor",
        phone="5550000",
    )
    client, session = till(cashier, register_a)
    r = checkout(client, session, [line(tile, "1")], [cash("30.00")], customer=str(trade.pk))
    assert r.status_code == 201, r.content
    assert r.json()["price_type"] == "wholesale" and r.json()["customer_name"] == trade.name
    walk_in = checkout(
        client,
        session,
        [line(tile, "1")],
        [cash("35.00")],
        customer_name="Mr Rahman",
        customer_phone="5551234",
    )
    assert walk_in.json()["customer_name"] == "Mr Rahman"
    assert walk_in.json()["number"] == "INV-A-000002"
