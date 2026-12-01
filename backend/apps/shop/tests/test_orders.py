"""Phase 5 acceptance: online orders reserve stock with the inventory services the
POS uses, duplicate requests and payment events change nothing twice, customers see
accurate statuses, and a sandbox purchase can be refunded."""

import datetime
from decimal import Decimal as D

import pytest
from django.core import mail
from django.utils import timezone

from apps.audit.models import AuditEvent
from apps.inventory.models import StockBalance, StockMovement, StockReservation
from apps.inventory.services import reconcile
from apps.payments.models import OnlinePayment, PaymentEvent, PaymentRefund
from apps.payments.providers import sandbox
from apps.shop import services
from apps.shop.models import OnlineOrder

from .helpers import add, checkout, key, sandbox_pay, success_event, webhook

pytestmark = pytest.mark.django_db


def balance(variant, warehouse):
    rows = StockBalance.objects.filter(variant=variant, warehouse=warehouse)
    return sum(b.on_hand for b in rows), sum(b.reserved for b in rows)


@pytest.fixture
def cement_in_stock(materials, stock_in, warehouse_a, warehouse_b):
    stock_in(materials["cement"], warehouse_a, "10", "14.00")
    stock_in(materials["cement"], warehouse_b, "30", "14.00")
    return materials["cement"]


def test_order_reserves_stock_and_payment_confirms_it(
    org, store, shopper, cement_in_stock, warehouse_b, django_capture_on_commit_callbacks
):
    add(shopper, (cement_in_stock, "4"))  # 74.00 + 25.00 delivery
    with django_capture_on_commit_callbacks(execute=True):
        r = checkout(shopper, "99.00")
    assert r.status_code == 201, r.content
    body = r.json()
    order = body["order"]
    assert order["number"] == "WEB-000001"
    assert (order["status"], order["payment_status"], order["fulfilment_status"]) == (
        "pending_payment",
        "unpaid",
        "unfulfilled",
    )
    assert order["total"] == "99.00" and order["delivery_fee"] == "25.00"
    assert balance(cement_in_stock, warehouse_b) == (D("30"), D("4"))
    assert StockReservation.objects.filter(reference="WEB-000001", status="active").count() == 1
    assert shopper.get("/api/v1/shop/cart/").json()["lines"] == []  # the cart is now the order
    assert body["checkout_url"].endswith(OnlinePayment.objects.get().provider_reference)
    assert mail.outbox[-1].subject == "We received your order WEB-000001"

    with django_capture_on_commit_callbacks(execute=True):
        paid = sandbox_pay(shopper, body["checkout_url"])
    assert paid.status_code == 200 and paid.json()["result"] == "order_paid"
    mine = shopper.get(f"/api/v1/shop/orders/WEB-000001/?key={order['key']}").json()
    assert (mine["status"], mine["payment_status"]) == ("confirmed", "paid")
    assert mine["paid_total"] == "99.00"
    assert mail.outbox[-1].subject == "Payment received for order WEB-000001"
    assert reconcile(org.id) == []
    assert AuditEvent.objects.filter(action="online_order.paid").count() == 1


def test_browser_prices_are_never_trusted(store, shopper, cement_in_stock, warehouse_b):
    add(shopper, (cement_in_stock, "2"))
    r = checkout(shopper, "1.00")
    assert r.status_code == 409 and r.json()["error"]["code"] == "price_changed"
    assert "62.00" in r.json()["error"]["message"]
    assert OnlineOrder.objects.count() == 0
    assert balance(cement_in_stock, warehouse_b) == (D("30"), D("0"))


def test_reserved_stock_cannot_be_sold_twice(
    store, shopper, materials, stock_in, warehouse_a, client_for, make_user, role, branch_a
):
    """The online order and the POS draw on the same free stock."""
    from apps.pos.models import Register
    from apps.pos.services import open_session
    from apps.sales import services as sales

    cement = materials["cement"]
    stock_in(cement, warehouse_a, "5")
    add(shopper, (cement, "4"))
    r = checkout(shopper, "74.00", pickup=warehouse_a)
    assert r.status_code == 201, r.content
    cashier = make_user("cashier", (role("Cashier"), branch_a))
    register = Register.objects.create(
        organization=cement.organization,
        branch=branch_a,
        warehouse=warehouse_a,
        code="T1",
        name="T1",
    )
    session = open_session(register=register, user=cashier, opening_float=D(0))
    with pytest.raises(sales.InsufficientStock):
        sales.checkout(
            session=session,
            user=cashier,
            idempotency_key=key(),
            lines=[sales.LineInput(cement, D("2"))],
            payments=[sales.PaymentInput("cash", D("37.00"))],
        )
    other = client_for(None)
    add(other, (cement, "2"))
    assert checkout(other, "37.00", pickup=warehouse_a).status_code == 409


def test_duplicate_checkout_returns_the_same_order(store, shopper, cement_in_stock):
    add(shopper, (cement_in_stock, "2"))
    k = key()
    first = checkout(shopper, "62.00", idem=k)
    again = checkout(shopper, "62.00", idem=k)
    assert (first.status_code, again.status_code) == (201, 200)
    assert first.json()["order"]["number"] == again.json()["order"]["number"]
    assert OnlineOrder.objects.count() == 1
    assert StockReservation.objects.count() == 1
    assert OnlinePayment.objects.count() == 1  # the open checkout is reused
    changed = checkout(shopper, "62.00", idem=k, contact_name="Someone Else")
    assert changed.status_code == 409
    assert changed.json()["error"]["code"] == "idempotency_key_reused"


def test_duplicate_and_forged_webhooks_change_nothing(store, shopper, cement_in_stock):
    add(shopper, (cement_in_stock, "2"))
    checkout(shopper, "62.00")
    payment = OnlinePayment.objects.get()
    body = success_event(payment)
    assert webhook(shopper, body).json()["result"] == "order_paid"
    assert webhook(shopper, body).json()["result"] == "duplicate"
    assert PaymentEvent.objects.count() == 1
    # A new event id for the same payment is recognised as already recorded.
    assert webhook(shopper, success_event(payment)).json()["result"] == "already_recorded"
    order = OnlineOrder.objects.get()
    assert order.paid_total == D("62.00") and order.payment_status == "paid"

    forged = webhook(shopper, success_event(payment), signature="t=1,v1=00")
    assert forged.status_code == 400 and forged.json()["error"]["code"] == "invalid_webhook"
    wrong_secret = sandbox.sign(body, secret="not-the-secret")
    assert webhook(shopper, body, signature=wrong_secret).status_code == 400
    old = sandbox.sign(body, timestamp=int(timezone.now().timestamp()) - 3600)
    assert webhook(shopper, body, signature=old).status_code == 400
    assert PaymentEvent.objects.count() == 2


def test_declined_payment_can_be_retried(store, shopper, cement_in_stock):
    add(shopper, (cement_in_stock, "2"))
    body = checkout(shopper, "62.00").json()
    number, k = body["order"]["number"], body["order"]["key"]
    declined = sandbox_pay(shopper, body["checkout_url"], "fail")
    assert declined.json()["result"] == "payment_failed"
    order = shopper.get(f"/api/v1/shop/orders/{number}/?key={k}").json()
    assert order["payment_status"] == "unpaid" and order["can_pay"] is True
    assert order["payments"][0]["status"] == "failed"
    again = shopper.post(f"/api/v1/shop/orders/{number}/pay/?key={k}").json()
    assert again["checkout_url"] != body["checkout_url"]
    assert sandbox_pay(shopper, again["checkout_url"]).json()["result"] == "order_paid"
    # The finished checkout cannot be used again.
    assert sandbox_pay(shopper, again["checkout_url"]).status_code == 409


def test_staff_refund_cancels_and_releases_stock(
    store,
    shopper,
    cement_in_stock,
    warehouse_b,
    client_for,
    make_user,
    role,
    branch_b,
    django_capture_on_commit_callbacks,
):
    add(shopper, (cement_in_stock, "2"))
    body = checkout(shopper, "62.00").json()
    sandbox_pay(shopper, body["checkout_url"])
    order = OnlineOrder.objects.get()
    assert order.branch_id == branch_b.pk  # delivered from WH B

    cashier = client_for(make_user("cashier.b", (role("Cashier"), branch_b)))
    refused = cashier.post(
        f"/api/v1/online-orders/{order.pk}/refund/", {"idempotency_key": key(), "reason": "x"}
    )
    assert refused.status_code == 403
    manager = client_for(make_user("manager.b", (role("Branch Manager"), branch_b)))
    k = key()
    with django_capture_on_commit_callbacks(execute=True):
        r = manager.post(
            f"/api/v1/online-orders/{order.pk}/refund/",
            {"idempotency_key": k, "reason": "Customer changed their mind"},
        )
    assert r.status_code == 200, r.content
    data = r.json()
    assert (data["status"], data["payment_status"], data["fulfilment_status"]) == (
        "cancelled",
        "refunded",
        "not_required",
    )
    assert data["refunded_total"] == "62.00"
    assert data["refunds"][0]["status"] == "succeeded"
    assert balance(cement_in_stock, warehouse_b) == (D("30"), D("0"))
    retry = manager.post(
        f"/api/v1/online-orders/{order.pk}/refund/",
        {"idempotency_key": k, "reason": "Customer changed their mind"},
    )
    assert retry.status_code == 200 and PaymentRefund.objects.count() == 1
    second = manager.post(
        f"/api/v1/online-orders/{order.pk}/refund/", {"idempotency_key": key(), "reason": "again"}
    )
    assert second.status_code == 409
    customer_view = shopper.get(f"/api/v1/shop/orders/{order.number}/?key={order.access_token}")
    assert customer_view.json()["payment_status"] == "refunded"
    assert mail.outbox[-1].subject == f"Refund issued for order {order.number}"


def test_a_payment_after_cancellation_is_refunded_automatically(
    store, shopper, cement_in_stock, warehouse_b, django_capture_on_commit_callbacks
):
    add(shopper, (cement_in_stock, "2"))
    body = checkout(shopper, "62.00").json()
    number, k = body["order"]["number"], body["order"]["key"]
    payment = OnlinePayment.objects.get()
    cancelled = shopper.post(f"/api/v1/shop/orders/{number}/cancel/?key={k}")
    assert cancelled.json()["status"] == "cancelled"
    assert balance(cement_in_stock, warehouse_b) == (D("30"), D("0"))
    with django_capture_on_commit_callbacks(execute=True):
        result = webhook(shopper, success_event(payment)).json()["result"]
    assert result == "payment_not_applied"
    payment.refresh_from_db()
    assert payment.applied_to_order is False and payment.refunded_amount == D("62.00")
    order = OnlineOrder.objects.get()
    assert order.paid_total == 0 and order.status == "cancelled"


def test_unpaid_orders_expire_and_release_stock(store, shopper, cement_in_stock, warehouse_b):
    add(shopper, (cement_in_stock, "3"))
    body = checkout(shopper, "80.50").json()
    assert balance(cement_in_stock, warehouse_b)[1] == D("3")
    assert services.expire_unpaid_orders() == 0
    later = timezone.now() + datetime.timedelta(minutes=31)
    assert services.expire_unpaid_orders(later) == 1
    order = OnlineOrder.objects.get()
    assert order.status == "expired"
    assert balance(cement_in_stock, warehouse_b) == (D("30"), D("0"))
    assert OnlinePayment.objects.get().status == "cancelled"
    pay = shopper.post(f"/api/v1/shop/orders/{order.number}/pay/?key={body['order']['key']}")
    assert pay.status_code == 409


def test_pickup_order_is_handed_over_and_issues_stock(
    org, store, shopper, cement_in_stock, warehouse_a, client_for, make_user, role, branch_a
):
    add(shopper, (cement_in_stock, "2"))
    body = checkout(shopper, "37.00", pickup=warehouse_a).json()
    assert body["order"]["delivery_fee"] == "0.00"
    order = OnlineOrder.objects.get()
    cashier = client_for(make_user("cashier", (role("Cashier"), branch_a)))
    early = cashier.post(f"/api/v1/online-orders/{order.pk}/hand-over/")
    assert early.status_code == 409 and early.json()["error"]["code"] == "not_ready"
    sandbox_pay(shopper, body["checkout_url"])
    assert (
        cashier.post(f"/api/v1/online-orders/{order.pk}/ready/").json()["fulfilment_status"]
        == "ready_for_pickup"
    )
    done = cashier.post(f"/api/v1/online-orders/{order.pk}/hand-over/").json()
    assert (done["status"], done["fulfilment_status"]) == ("completed", "fulfilled")
    assert balance(cement_in_stock, warehouse_a) == (D("8"), D("0"))
    issue = StockMovement.objects.get(document_type="online_order")
    assert issue.quantity == D("-2") and issue.document_number == order.number
    assert reconcile(org.id) == []
    refund = client_for(make_user("mgr", (role("Branch Manager"), branch_a))).post(
        f"/api/v1/online-orders/{order.pk}/refund/", {"idempotency_key": key(), "reason": "x"}
    )
    assert refund.status_code == 409  # handed over: take it back as a return


def test_staff_see_only_their_branches_orders(
    store, shopper, cement_in_stock, warehouse_a, client_for, make_user, role, branch_a, branch_b
):
    add(shopper, (cement_in_stock, "1"))
    checkout(shopper, "18.50", pickup=warehouse_a)
    order = OnlineOrder.objects.get()
    mine = client_for(make_user("m.a", (role("Branch Manager"), branch_a)))
    theirs = client_for(make_user("m.b", (role("Branch Manager"), branch_b)))
    assert mine.get("/api/v1/online-orders/").json()["count"] == 1
    assert theirs.get("/api/v1/online-orders/").json()["count"] == 0
    assert theirs.get(f"/api/v1/online-orders/{order.pk}/").status_code == 404
    assert (
        theirs.post(f"/api/v1/online-orders/{order.pk}/cancel/", {"reason": "x"}).status_code == 404
    )
    assert (
        mine.post(f"/api/v1/online-orders/{order.pk}/cancel/", {"reason": "Out of stock"}).json()[
            "status"
        ]
        == "cancelled"
    )


def test_customers_reach_only_their_own_orders(
    store, shopper, shop_account, cement_in_stock, warehouse_a, client_for
):
    account = shop_account("own@example.com")
    add(account, (cement_in_stock, "1"))
    number = checkout(account, "18.50", pickup=warehouse_a).json()["order"]["number"]
    assert [o["number"] for o in account.get("/api/v1/shop/orders/").json()] == [number]
    assert account.get(f"/api/v1/shop/orders/{number}/").status_code == 200
    stranger = client_for(None)
    assert stranger.get(f"/api/v1/shop/orders/{number}/").status_code == 404
    assert stranger.get(f"/api/v1/shop/orders/{number}/?key=guess").status_code == 404
    assert stranger.get("/api/v1/shop/orders/").status_code == 403
    found = stranger.post(
        "/api/v1/shop/orders/track/", {"number": number.lower(), "email": "BUYER@example.com"}
    )
    assert found.status_code == 200
    assert (
        stranger.get(f"/api/v1/shop/orders/{number}/?key={found.json()['key']}").status_code == 200
    )
    wrong = stranger.post(
        "/api/v1/shop/orders/track/", {"number": number, "email": "x@example.com"}
    )
    assert wrong.status_code == 404


def test_guest_checkout_can_be_turned_off(store, shopper, cement_in_stock):
    store.allow_guest_checkout = False
    store.save()
    add(shopper, (cement_in_stock, "1"))
    r = checkout(shopper, "43.50")
    assert r.status_code == 400 and r.json()["error"]["code"] == "sign_in_required"


def test_store_settings_need_an_organization_wide_grant(
    store, owner, client_for, make_user, role, branch_a, warehouse_a
):
    manager = client_for(make_user("m", (role("Branch Manager"), branch_a)))
    assert manager.get("/api/v1/store-settings/").status_code == 403
    client = client_for(owner)
    current = client.get("/api/v1/store-settings/").json()
    current["delivery_fee"] = "30.00"
    r = client.put("/api/v1/store-settings/", current, format="json")
    assert r.status_code == 200 and r.json()["delivery_fee"] == "30.00"
    assert AuditEvent.objects.filter(action="store_settings.updated").exists()
