"""The cross-phase business acceptance scenario (development document, section 14),
run end to end over the API as the Phase 10 regression test:

1. A procurement officer orders 100 boxes of tiles from a supplier.
2. The warehouse receives the 100 boxes into Warehouse A.
3. The receipt creates stock movements, balances and a valuation.
4. An online customer orders 10 boxes; 5. a till customer buys 5 boxes.
6. Stock is reserved or issued without overselling.
7. Each sale keeps its own price, payment and customer details.
8. Inventory shows the right remaining quantity (85 boxes).
9. Invoices, payments, journals and audit records exist exactly once, even when the
   requests and payment events are repeated.
"""

from decimal import Decimal as D

import pytest
from django.db.models import Sum

from apps.accounting.models import JournalEntry, PostingEvent
from apps.accounting.outbox import process_pending
from apps.accounting.reports import inventory_reconciliation, trial_balance
from apps.accounting.tests import conftest as accounting_fixtures
from apps.audit.models import AuditEvent
from apps.catalog.models import Product
from apps.inventory.models import StockBalance, StockMovement, VariantCost
from apps.inventory.services import reconcile
from apps.payments.models import OnlinePayment, PaymentEvent
from apps.purchasing.models import GoodsReceipt, PurchaseOrder
from apps.sales.models import Sale, SalePayment
from apps.sales.tests import conftest as till_fixtures
from apps.sales.tests.helpers import cash, line
from apps.sales.tests.helpers import checkout as till_checkout
from apps.shop.models import OnlineOrder, StoreSettings
from apps.shop.tests.helpers import add, sandbox_pay, success_event, webhook
from apps.shop.tests.helpers import checkout as web_checkout
from apps.suppliers.models import Supplier

pytestmark = pytest.mark.django_db

# Fixtures shared with the accounting and till tests.
books = accounting_fixtures.books
register_a = till_fixtures.register_a
till = till_fixtures.till

BOX = D("1.44")  # m² of tiles in one box


def available(variant, warehouse):
    totals = StockBalance.objects.filter(variant=variant, warehouse=warehouse).aggregate(
        on_hand=Sum("on_hand"), reserved=Sum("reserved")
    )
    return totals["on_hand"], totals["reserved"], totals["on_hand"] - totals["reserved"]


def test_purchase_receive_sell_online_and_at_the_till_exactly_once(
    books,
    org,
    branch_a,
    warehouse_a,
    materials,
    units,
    make_user,
    role,
    client_for,
    register_a,
    till,
    django_capture_on_commit_callbacks,
):
    tile, box = materials["tile"], units["box"]
    supplier = Supplier.objects.create(organization=org, code="GTC", name="Gulf Tiles Co")
    buyer = make_user("buyer", (role("Procurement Officer"), warehouse_a))
    storeman = make_user("storeman", (role("Warehouse Supervisor"), warehouse_a))
    cashier = make_user("cashier", (role("Cashier"), branch_a))

    # 1. The purchase order: 100 boxes at 40.00 a box.
    po = client_for(buyer).post(
        "/api/v1/purchase-orders/",
        {
            "supplier": str(supplier.id),
            "warehouse": str(warehouse_a.id),
            "submit": True,
            "lines": [
                {
                    "variant": str(tile.id),
                    "unit": str(box.id),
                    "quantity": "100",
                    "unit_price": "40.00",
                }
            ],
        },
        format="json",
    )
    assert po.status_code == 201, po.json()
    order = po.json()
    assert order["status"] == "approved" and order["total"] == "4000.00"

    # 2–3. The warehouse receives all 100 boxes: one receipt, one movement, valued at cost.
    url = f"/api/v1/purchase-orders/{order['id']}/receive/"
    delivery = {"lines": [{"line": order["lines"][0]["id"], "quantity": "100"}]}
    with django_capture_on_commit_callbacks(execute=True):
        received = client_for(storeman).post(url, delivery, format="json")
    assert received.status_code == 200, received.json()
    assert received.json()["status"] == "received"
    assert GoodsReceipt.objects.count() == 1
    assert StockMovement.objects.filter(variant=tile, movement_type="purchase_receipt").count() == 1
    assert available(tile, warehouse_a) == (100 * BOX, 0, 100 * BOX)
    cost = VariantCost.objects.get(variant=tile)
    assert cost.value == D("4000.00") and cost.quantity == 100 * BOX

    # 4. An online customer orders 10 boxes for delivery from Warehouse A and pays.
    StoreSettings.objects.create(
        organization=org,
        pricing_branch=branch_a,
        delivery_warehouse=warehouse_a,
        delivery_fee=D("25.00"),
        free_delivery_over=D("500.00"),
    )
    Product.objects.filter(pk=tile.product_id).update(sell_online=True)
    shopper = client_for(None)
    add(shopper, (tile, "10", box))
    with django_capture_on_commit_callbacks(execute=True):
        placed = web_checkout(shopper, "504.00", idem="web-order-0001")  # 10 × 50.40, free delivery
    assert placed.status_code == 201, placed.content
    with django_capture_on_commit_callbacks(execute=True):
        again = web_checkout(shopper, "504.00", idem="web-order-0001")
    assert again.json()["order"]["number"] == placed.json()["order"]["number"]
    with django_capture_on_commit_callbacks(execute=True):
        assert sandbox_pay(shopper, placed.json()["checkout_url"]).status_code == 200
    payment = OnlinePayment.objects.get()
    with django_capture_on_commit_callbacks(execute=True):
        webhook(shopper, success_event(payment))  # the provider repeats its event
    assert OnlineOrder.objects.count() == 1 and OnlinePayment.objects.count() == 1

    # 5. A till customer buys 5 boxes with cash, and the till resends the request.
    client, session = till(cashier, register_a)
    sale_body = ([line(tile, "5", unit=str(box.pk))], [cash("252.00", "300.00")])
    with django_capture_on_commit_callbacks(execute=True):
        sold = till_checkout(
            client, session, *sale_body, expected_total="252.00", idempotency_key="till-sale-0001"
        )
        resent = till_checkout(
            client, session, *sale_body, expected_total="252.00", idempotency_key="till-sale-0001"
        )
    assert sold.status_code == 201, sold.content
    assert resent.json()["number"] == sold.json()["number"]
    assert Sale.objects.count() == 1 and SalePayment.objects.count() == 1

    # 6 and 8. 5 boxes left the shelf, 10 are held for the web order: 85 remain to sell.
    on_hand, reserved, free = available(tile, warehouse_a)
    assert (on_hand, reserved, free) == (95 * BOX, 10 * BOX, 85 * BOX)
    assert reconcile(org.id) == []

    # 7. Each sale keeps its own price, payment and customer.
    web = OnlineOrder.objects.get()
    assert (web.total, web.contact_name, web.payment_status) == (D("504.00"), "Mona Buyer", "paid")
    till_sale = Sale.objects.get()
    assert (till_sale.total, till_sale.customer_id) == (D("252.00"), None)
    assert till_sale.payments.get().method == "cash"

    # 9. Journals are posted once per event however often posting runs.
    process_pending()
    process_pending()
    events = PostingEvent.objects.all()
    assert events.count() == events.values("kind", "source_id").distinct().count()
    assert not events.exclude(status__in=["posted", "skipped"]).exists()
    assert JournalEntry.objects.filter(event__isnull=False).count() == (
        events.filter(status="posted").count()
    )
    day = till_sale.created_at.date()
    tb = trial_balance(org.id, date_from=day.replace(month=1, day=1), date_to=day)
    assert tb["balanced"]
    assert inventory_reconciliation(org.id)["reconciled"]
    # Audit: one receipt, one paid web order, one till sale.
    actions = list(AuditEvent.objects.values_list("action", flat=True))
    assert actions.count("goods_receipt.created") == 1
    assert actions.count("sale.completed") == 1
    events_seen = PaymentEvent.objects.values_list("event_id", flat=True)
    assert len(events_seen) == len(set(events_seen)) >= 1
    assert PurchaseOrder.objects.get().status == "received"
