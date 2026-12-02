"""Phase 6 acceptance: an online order is picked from its warehouse's reservations,
scheduled on a driver and vehicle, dispatched and confirmed with proof of delivery;
partial picks and deliveries keep the rest open; delivery status is separate from
payment and order status; proof is access-controlled; delivery charges reach the
order total."""

import json
from decimal import Decimal as D

import pytest
from django.core import mail

from apps.audit.models import AuditEvent
from apps.delivery.models import (
    Delivery,
    DeliveryStatus,
    DeliveryZone,
    PickList,
    ProofOfDelivery,
    Vehicle,
)
from apps.inventory.models import StockBalance, StockMovement, StockReservation
from apps.inventory.services import reconcile
from apps.shop.models import OrderNotification

from .conftest import JPEG, signature

pytestmark = pytest.mark.django_db


def balance(variant, warehouse):
    rows = StockBalance.objects.filter(variant=variant, warehouse=warehouse)
    return sum(b.on_hand for b in rows), sum(b.reserved for b in rows)


def code(response):
    return response.json()["error"]["code"]


def pick(client, order, picked=None):
    r = client.post("/api/v1/pick-lists/", {"order": str(order.pk)}, format="json")
    assert r.status_code == 201, r.content
    body = r.json()
    if picked is not None:
        picked = {body["lines"][i]["id"]: q for i, q in picked.items()}
    r = client.post(
        f"/api/v1/pick-lists/{body['id']}/confirm/", {"picked": picked or {}}, format="json"
    )
    assert r.status_code == 200, r.content
    return r.json()


def plan_and_send(client, order, crew, date, quantities=None):
    driver, vehicle = crew
    body = {"order": str(order.pk)}
    if quantities:
        body["quantities"] = quantities
    r = client.post("/api/v1/deliveries/", body, format="json")
    assert r.status_code == 201, r.content
    delivery = r.json()
    r = client.post(
        f"/api/v1/deliveries/{delivery['id']}/schedule/",
        {
            "scheduled_date": date,
            "slot": "morning",
            "driver": str(driver.pk),
            "vehicle": str(vehicle.pk),
        },
        format="json",
    )
    assert r.status_code == 200, r.content
    r = client.post(f"/api/v1/deliveries/{delivery['id']}/dispatch/")
    assert r.status_code == 200, r.content
    return r.json()


def deliver(client, delivery_id, delivered=None, **files):
    body = {"recipient_name": "Site foreman", "latitude": "25.285400", "longitude": "51.531000"}
    body.update(files or {"signature": signature()})
    if delivered is not None:
        body["delivered"] = json.dumps(delivered)
    return client.post(f"/api/v1/deliveries/{delivery_id}/complete/", body, format="multipart")


def test_gate_online_order_picked_dispatched_and_delivered(
    org,
    store,
    shopper,
    cement,
    warehouse_b,
    paid_order,
    supervisor,
    driver_user,
    crew,
    tomorrow,
    client_for,
    django_capture_on_commit_callbacks,
):
    order = paid_order(cement, "4", "99.00")
    staff = client_for(supervisor)
    assert balance(cement, warehouse_b) == (D("40"), D("4"))

    # Picking lists the reserved location and quantity, in base units.
    r = staff.post("/api/v1/pick-lists/", {"order": str(order.pk)}, format="json")
    assert r.status_code == 201, r.content
    pick_list = r.json()
    assert [(ln["location_code"], ln["quantity"]) for ln in pick_list["lines"]] == [
        ("MAIN", "4.0000")
    ]
    again = staff.post("/api/v1/pick-lists/", {"order": str(order.pk)}, format="json")
    assert again.status_code == 409 and code(again) == "pick_open"
    r = staff.post(f"/api/v1/pick-lists/{pick_list['id']}/confirm/", {}, format="json")
    assert r.status_code == 200 and r.json()["status"] == "picked"

    # Plan, assign the crew and dispatch. The customer hears about each step.
    with django_capture_on_commit_callbacks(execute=True):
        sent = plan_and_send(staff, order, crew, tomorrow)
    assert sent["status"] == "out_for_delivery" and sent["attempts"] == 1
    assert sent["weight_kg"] == "200.000"
    subjects = [m.subject for m in mail.outbox]
    assert f"Delivery of order {order.number} on {tomorrow}" in subjects
    assert f"Order {order.number} is on its way" in subjects
    assert "Driver: Rashid, 5550001" in mail.outbox[-1].body

    # Delivery status is its own: the order is still open and paid.
    order.refresh_from_db()
    assert (order.status, order.payment_status) == ("confirmed", "paid")
    assert order.fulfilment_status == "unfulfilled"
    assert order.lines.get().picked_quantity == D("4")

    # The assigned driver confirms with a signature.
    driver = client_for(driver_user)
    with django_capture_on_commit_callbacks(execute=True):
        r = deliver(driver, sent["id"])
    assert r.status_code == 200, r.content
    done = r.json()
    assert done["status"] == "delivered" and done["proof"]["recipient_name"] == "Site foreman"
    assert done["proof"]["signature_url"].endswith("/proof/signature/")
    assert mail.outbox[-1].subject == f"Order {order.number} was delivered"

    # Stock: the reservation is consumed and the sale issued against the delivery.
    assert balance(cement, warehouse_b) == (D("36"), D("0"))
    issue = StockMovement.objects.get(movement_type="sales_issue")
    assert (issue.document_type, issue.document_number) == ("delivery", sent["number"])
    assert reconcile(org.id) == []

    order.refresh_from_db()
    assert (order.status, order.fulfilment_status, order.payment_status) == (
        "completed",
        "fulfilled",
        "paid",
    )
    # The customer sees the delivery and who received it, never the proof files.
    mine = shopper.get(f"/api/v1/shop/orders/{order.number}/?key={order.access_token}").json()
    (customer_delivery,) = mine["deliveries"]
    assert customer_delivery["status"] == "delivered"
    assert customer_delivery["recipient_name"] == "Site foreman"
    assert "proof" not in customer_delivery and "signature_url" not in json.dumps(mine)
    actions = set(AuditEvent.objects.values_list("action", flat=True))
    assert {
        "pick_list.created",
        "pick_list.picked",
        "delivery.planned",
        "delivery.scheduled",
        "delivery.dispatched",
        "delivery.delivered",
    } <= actions


def test_partial_pick_and_partial_delivery_keep_the_rest_open(
    org, store, cement, warehouse_b, paid_order, supervisor, crew, tomorrow, client_for,
    make_user, role, branch_b,
):  # fmt: skip
    order = paid_order(cement, "10", "210.00")
    staff = client_for(supervisor)
    line = order.lines.get()

    # Only 6 of 10 bags found on the shelf.
    pick(staff, order, picked={0: "6"})
    line.refresh_from_db()
    assert line.picked_quantity == D("6")
    over = staff.post(
        "/api/v1/deliveries/",
        {"order": str(order.pk), "quantities": {str(line.pk): "7"}},
        format="json",
    )
    assert over.status_code == 409 and code(over) == "not_picked"

    sent = plan_and_send(staff, order, crew, tomorrow)
    assert sent["weight_kg"] == "300.000"
    detail = staff.get(f"/api/v1/deliveries/{sent['id']}/").json()
    # The site accepts 4 bags; 2 come back.
    r = deliver(staff, sent["id"], delivered={detail["lines"][0]["id"]: "4"})
    assert r.status_code == 200, r.content
    order.refresh_from_db()
    line.refresh_from_db()
    assert (order.status, order.fulfilment_status) == ("confirmed", "partially_fulfilled")
    assert (line.picked_quantity, line.delivered_quantity) == (D("6"), D("4"))
    # 4 issued; the other 6 stay reserved (2 picked and back, 4 not yet picked).
    assert balance(cement, warehouse_b) == (D("36"), D("6"))
    assert reconcile(org.id) == []
    manager = client_for(make_user("mgr.b", (role("Branch Manager"), branch_b)))
    view = manager.get(f"/api/v1/online-orders/{order.pk}/").json()
    assert view["deliveries"][0]["status"] == "delivered"
    assert view["lines"][0]["delivered_quantity"] == "4.0000"
    assert view["ready_to_ship"] == {str(line.pk): "2.0000"}

    # The next pick list asks only for the 4 bags never picked.
    r = staff.post("/api/v1/pick-lists/", {"order": str(order.pk)}, format="json")
    assert [ln["quantity"] for ln in r.json()["lines"]] == ["4.0000"]
    staff.post(f"/api/v1/pick-lists/{r.json()['id']}/confirm/", {}, format="json")
    second = plan_and_send(staff, order, crew, tomorrow)
    assert second["weight_kg"] == "300.000"  # 2 returned + 4 newly picked
    assert deliver(staff, second["id"]).status_code == 200
    order.refresh_from_db()
    assert (order.status, order.fulfilment_status) == ("completed", "fulfilled")
    assert balance(cement, warehouse_b) == (D("30"), D("0"))
    assert StockReservation.objects.filter(reference=order.number, status="active").count() == 0
    assert reconcile(org.id) == []
    nothing = staff.post("/api/v1/pick-lists/", {"order": str(order.pk)}, format="json")
    assert nothing.status_code == 409  # the order is completed


def test_failed_delivery_is_rescheduled_and_reported(
    store,
    cement,
    paid_order,
    supervisor,
    driver_user,
    crew,
    tomorrow,
    client_for,
    django_capture_on_commit_callbacks,
):
    order = paid_order(cement, "2", "62.00")
    order.language = "ar"
    order.save(update_fields=["language"])
    staff = client_for(supervisor)
    pick(staff, order)
    sent = plan_and_send(staff, order, crew, tomorrow)
    driver = client_for(driver_user)

    other = driver.post(f"/api/v1/deliveries/{sent['id']}/fail/", {"reason": "other"})
    assert other.status_code == 400 and code(other) == "note_required"
    with django_capture_on_commit_callbacks(execute=True):
        r = driver.post(
            f"/api/v1/deliveries/{sent['id']}/fail/",
            {"reason": "nobody_at_site", "note": "Gate locked"},
            format="json",
        )
    assert r.status_code == 200 and r.json()["status"] == "failed"
    assert mail.outbox[-1].subject == f"تعذر توصيل الطلب {order.number}"
    assert "لم يكن أحد في الموقع" in mail.outbox[-1].body
    # Goods are back: still picked, still reserved.
    assert order.lines.get().picked_quantity == D("2")
    assert deliver(driver, sent["id"]).status_code == 409

    # Reschedule and go again.
    driver_obj, vehicle = crew
    r = staff.post(
        f"/api/v1/deliveries/{sent['id']}/schedule/",
        {
            "scheduled_date": tomorrow,
            "slot": "evening",
            "driver": str(driver_obj.pk),
            "vehicle": str(vehicle.pk),
        },
        format="json",
    )
    assert r.status_code == 200 and r.json()["status"] == "scheduled"
    assert driver.post(f"/api/v1/deliveries/{sent['id']}/dispatch/").json()["attempts"] == 2
    assert deliver(driver, sent["id"], photo=signature(JPEG, "photo.jpg")).status_code == 200
    statuses = [
        e["status"] for e in staff.get(f"/api/v1/deliveries/{sent['id']}/").json()["events"]
    ]
    assert statuses == [
        "planned",
        "scheduled",
        "out_for_delivery",
        "failed",
        "scheduled",
        "out_for_delivery",
        "delivered",
    ]
    report = staff.get(f"/api/v1/delivery-report/?from={tomorrow}&to={tomorrow}").json()
    (row,) = report["by_driver"]
    assert (row["name"], row["delivered"], row["failed_attempts"]) == ("Rashid", 1, 1)
    assert row["first_attempt_rate"] == "0.0"
    assert OrderNotification.objects.filter(order=order, kind="dlv_out").count() == 2


def test_vehicle_capacity_and_branch_are_checked(
    org, branch_a, store, cement, paid_order, supervisor, crew, tomorrow, client_for
):
    order = paid_order(cement, "4", "99.00")
    staff = client_for(supervisor)
    pick(staff, order)
    r = staff.post("/api/v1/deliveries/", {"order": str(order.pk)}, format="json")
    delivery_id = r.json()["id"]
    driver, _ = crew
    small = Vehicle.objects.create(
        organization=org, branch=driver.branch, plate_number="SMALL-1", capacity_kg=D("150")
    )
    body = {"scheduled_date": tomorrow, "slot": "morning", "driver": str(driver.pk)}
    r = staff.post(
        f"/api/v1/deliveries/{delivery_id}/schedule/",
        {**body, "vehicle": str(small.pk)},
        format="json",
    )
    assert r.status_code == 409 and code(r) == "over_capacity"  # 200 kg on a 150 kg pickup
    crew_view = staff.get(f"/api/v1/deliveries/{delivery_id}/crew/?date={tomorrow}&slot=morning")
    assert crew_view.status_code == 200
    assert {v["plate_number"] for v in crew_view.json()["vehicles"]} == {"123456", "SMALL-1"}
    assert [d["name"] for d in crew_view.json()["drivers"]] == ["Rashid"]
    elsewhere = Vehicle.objects.create(
        organization=org, branch=branch_a, plate_number="BIG-A", capacity_kg=D("9000")
    )
    r = staff.post(
        f"/api/v1/deliveries/{delivery_id}/schedule/",
        {**body, "vehicle": str(elsewhere.pk)},
        format="json",
    )
    assert r.status_code == 400 and code(r) == "wrong_branch"
    r = staff.post(
        f"/api/v1/deliveries/{delivery_id}/schedule/",
        {**body, "scheduled_date": "2020-01-01", "vehicle": str(small.pk)},
        format="json",
    )
    assert r.status_code == 400 and code(r) == "date_in_past"
    assert Delivery.objects.get(pk=delivery_id).status == DeliveryStatus.PLANNED


def test_permissions_follow_the_fulfilling_warehouse_and_the_assigned_driver(
    make_user,
    make_role,
    role,
    branch_a,
    store,
    cement,
    paid_order,
    supervisor,
    driver_user,
    crew,
    tomorrow,
    client_for,
):
    order = paid_order(cement, "2", "62.00")
    staff = client_for(supervisor)
    # Supervisors elsewhere cannot touch this order, and their lists stay empty.
    outsider = client_for(make_user("other.super", (role("Warehouse Supervisor"), branch_a)))
    r = outsider.post("/api/v1/pick-lists/", {"order": str(order.pk)}, format="json")
    assert r.status_code == 403
    cashier = client_for(make_user("cashier.x", (make_role("sales.view"), None)))
    assert cashier.post("/api/v1/pick-lists/", {"order": str(order.pk)}).status_code == 403
    assert cashier.get("/api/v1/deliveries/").status_code == 403

    pick(staff, order)
    sent = plan_and_send(staff, order, crew, tomorrow)
    assert outsider.get("/api/v1/deliveries/").json()["count"] == 0
    assert outsider.get(f"/api/v1/deliveries/{sent['id']}/").status_code == 404
    assert (
        outsider.post(f"/api/v1/deliveries/{sent['id']}/fail/", {"reason": "access"}).status_code
        == 404
    )

    # A driver sees only their own deliveries.
    driver = client_for(driver_user)
    assert driver.get("/api/v1/deliveries/").status_code == 403
    mine = driver.get("/api/v1/deliveries/mine/").json()
    assert [d["number"] for d in mine] == [sent["number"]]
    assert driver.get(f"/api/v1/deliveries/{sent['id']}/").status_code == 200
    assert (
        driver.post(f"/api/v1/deliveries/{sent['id']}/cancel/", {"reason": "x"}).status_code == 403
    )
    other_driver = client_for(make_user("driver.two", (role("Delivery Staff"), None)))
    assert other_driver.get("/api/v1/deliveries/mine/").json() == []
    assert deliver(other_driver, sent["id"]).status_code == 404

    # Proof files: staff in scope and the driver, nobody else.
    assert deliver(driver, sent["id"]).status_code == 200
    url = f"/api/v1/deliveries/{sent['id']}/proof/signature/"
    r = staff.get(url)
    assert r.status_code == 200 and r["Content-Type"] == "image/png"
    assert r["Cache-Control"] == "private, no-store"
    assert b"".join(r.streaming_content).startswith(b"\x89PNG")
    assert outsider.get(url).status_code == 404
    assert client_for(None).get(url).status_code == 403
    assert staff.get(f"/api/v1/deliveries/{sent['id']}/proof/photo/").status_code == 404
    proof = ProofOfDelivery.objects.get()
    assert proof.signature.name.startswith("pod/") and not proof.photo


def test_proof_is_required_and_checked(
    store, cement, paid_order, supervisor, crew, tomorrow, client_for
):
    order = paid_order(cement, "2", "62.00")
    staff = client_for(supervisor)
    pick(staff, order)
    sent = plan_and_send(staff, order, crew, tomorrow)
    url = f"/api/v1/deliveries/{sent['id']}/complete/"
    r = staff.post(url, {"recipient_name": "Foreman"}, format="multipart")
    assert r.status_code == 400 and code(r) == "proof_required"
    fake = signature(b"<svg onload=alert(1)>", "sig.png")
    r = staff.post(url, {"recipient_name": "Foreman", "signature": fake}, format="multipart")
    assert r.status_code == 400 and code(r) == "invalid_image"
    r = staff.post(url, {"recipient_name": " ", "signature": signature()}, format="multipart")
    assert r.status_code == 400
    assert Delivery.objects.get(pk=sent["id"]).status == DeliveryStatus.OUT_FOR_DELIVERY
    assert ProofOfDelivery.objects.count() == 0
    assert deliver(staff, sent["id"]).status_code == 200
    again = deliver(staff, sent["id"])
    assert again.status_code == 409 and code(again) == "not_out"  # no double delivery
    assert StockMovement.objects.filter(movement_type="sales_issue").count() == 1


def test_refund_waits_for_the_road_and_cancels_open_deliveries(
    make_user, role, branch_b, store, cement, warehouse_b, paid_order, supervisor, crew,
    tomorrow, client_for,
):  # fmt: skip
    manager = client_for(make_user("mgr.b", (role("Branch Manager"), branch_b)))
    staff = client_for(supervisor)
    order = paid_order(cement, "2", "62.00")
    pick(staff, order)
    sent = plan_and_send(staff, order, crew, tomorrow)
    refund = {"reason": "Customer changed their mind", "idempotency_key": "k-road-1"}
    r = manager.post(f"/api/v1/online-orders/{order.pk}/refund/", refund, format="json")
    assert r.status_code == 409 and code(r) == "out_for_delivery"
    cancel = staff.post(f"/api/v1/deliveries/{sent['id']}/cancel/", {"reason": "x"})
    assert cancel.status_code == 409 and code(cancel) == "out_for_delivery"

    # A planned delivery is cancelled with the refund, and the stock released.
    other = paid_order(cement, "2", "62.00")
    pick(staff, other)
    planned = staff.post("/api/v1/deliveries/", {"order": str(other.pk)}, format="json").json()
    refund2 = {"reason": "Out of budget", "idempotency_key": "k-road-2"}
    r = manager.post(f"/api/v1/online-orders/{other.pk}/refund/", refund2, format="json")
    assert r.status_code == 200, r.content
    assert Delivery.objects.get(pk=planned["id"]).status == DeliveryStatus.CANCELLED
    assert PickList.objects.filter(order=other, status="open").count() == 0
    # The first order still holds its 2 bags.
    assert balance(cement, warehouse_b) == (D("40"), D("2"))

    # Once something was delivered, a refund needs a return first.
    deliver(
        staff,
        sent["id"],
        delivered={staff.get(f"/api/v1/deliveries/{sent['id']}/").json()["lines"][0]["id"]: "1"},
    )
    refund3 = {"reason": "Rest not needed", "idempotency_key": "k-road-3"}
    r = manager.post(f"/api/v1/online-orders/{order.pk}/refund/", refund3, format="json")
    assert r.status_code == 409 and code(r) == "already_fulfilled"


def test_pickup_orders_are_not_delivered(
    store, cement, materials, stock_in, warehouse_a, paid_order, supervisor, client_for,
    make_user, role, branch_a,
):  # fmt: skip
    stock_in(cement, warehouse_a, "5", "14.00")
    order = paid_order(cement, "1", "18.50", pickup=warehouse_a)
    manager = client_for(make_user("mgr.a", (role("Branch Manager"), branch_a)))
    r = manager.post("/api/v1/pick-lists/", {"order": str(order.pk)}, format="json")
    assert r.status_code == 409 and code(r) == "not_delivery"


def test_zone_charges_reach_the_checkout_total(
    org, store, shopper, cement, paid_order, django_capture_on_commit_callbacks
):
    from apps.shop.tests.helpers import add, checkout

    doha = DeliveryZone.objects.create(
        organization=org, code="DOH", name="Doha", base_fee=D("30.00"),
        free_over=D("1000.00"), heavy_over_kg=D("150"), heavy_fee=D("50.00"),
    )  # fmt: skip
    DeliveryZone.objects.create(organization=org, code="RAY", name="Rayyan", base_fee=D("40"))
    config = shopper.get("/api/v1/shop/config/").json()
    assert [z["code"] for z in config["delivery_zones"]] == ["DOH", "RAY"]

    add(shopper, (cement, "2"))  # 37.00, 100 kg
    cart = shopper.get(f"/api/v1/shop/cart/?method=delivery&zone={doha.pk}").json()
    assert (cart["delivery_fee"], cart["total"], cart["weight_kg"]) == ("30.00", "67.00", "100.000")
    add(shopper, (cement, "4"))  # 74.00, 200 kg: heavy-load fee
    cart = shopper.get(f"/api/v1/shop/cart/?method=delivery&zone={doha.pk}").json()
    assert (cart["delivery_fee"], cart["total"]) == ("80.00", "154.00")

    r = checkout(shopper, "154.00")
    assert r.status_code == 400 and code(r) == "zone_required"
    with django_capture_on_commit_callbacks(execute=True):
        r = checkout(shopper, "154.00", delivery_zone=str(doha.pk))
    assert r.status_code == 201, r.content
    order = r.json()["order"]
    assert (order["delivery_fee"], order["total"]) == ("80.00", "154.00")
    assert order["delivery_zone"]["code"] == "DOH"


def test_dashboard_lists_work_to_do(
    store, cement, paid_order, supervisor, crew, tomorrow, client_for
):
    first = paid_order(cement, "2", "62.00")
    second = paid_order(cement, "2", "62.00")
    staff = client_for(supervisor)
    pick(staff, second)
    sent = plan_and_send(staff, second, crew, tomorrow)
    board = staff.get(f"/api/v1/delivery-dashboard/?date={tomorrow}").json()
    assert [o["number"] for o in board["orders_to_pick"]] == [first.number]
    assert board["orders_to_plan"] == []
    assert board["by_status"]["out_for_delivery"] == 1
    assert board["by_driver"][0]["driver"] == "Rashid" and board["by_driver"][0]["out"] == 1
    assert sent["number"]


def test_zones_drivers_and_vehicles_are_managed_in_scope(
    org, make_user, role, branch_a, branch_b, owner, driver_user, client_for
):
    manager_a = client_for(make_user("mgr.a", (role("Branch Manager"), branch_a)))
    boss = client_for(owner)
    zone = {"code": "doh", "name": "Doha", "base_fee": "30.00", "free_over": "1000.00"}
    # Zones are store-wide: a branch manager cannot add one, the owner can.
    assert manager_a.post("/api/v1/delivery-zones/", zone, format="json").status_code == 403
    r = boss.post("/api/v1/delivery-zones/", zone, format="json")
    assert r.status_code == 201, r.content
    dup = boss.post("/api/v1/delivery-zones/", {**zone, "code": "DOH"}, format="json")
    assert dup.status_code == 400
    bad = boss.post(
        "/api/v1/delivery-zones/", {**zone, "code": "X", "base_fee": "-1"}, format="json"
    )
    assert bad.status_code == 400
    assert manager_a.get("/api/v1/delivery-zones/").json()["count"] == 1

    # Drivers and vehicles belong to a branch.
    driver = {"name": "Imran", "phone": "5550002", "branch": str(branch_a.pk)}
    assert manager_a.post("/api/v1/drivers/", driver, format="json").status_code == 201
    other = {**driver, "branch": str(branch_b.pk)}
    assert manager_a.post("/api/v1/drivers/", other, format="json").status_code == 403
    linked = {**other, "name": "Rashid", "user": str(driver_user.pk)}
    assert boss.post("/api/v1/drivers/", linked, format="json").status_code == 201
    twice = boss.post("/api/v1/drivers/", {**linked, "name": "Again"}, format="json")
    assert twice.status_code == 400
    vehicle = {
        "plate_number": "ab 123",
        "kind": "van",
        "capacity_kg": "900",
        "branch": str(branch_a.pk),
    }
    r = manager_a.post("/api/v1/vehicles/", vehicle, format="json")
    assert r.status_code == 201 and r.json()["plate_number"] == "AB 123"
    assert manager_a.post("/api/v1/vehicles/", vehicle, format="json").status_code == 400
    zero = {**vehicle, "plate_number": "Z1", "capacity_kg": "0"}
    assert manager_a.post("/api/v1/vehicles/", zero, format="json").status_code == 400
    assert [d["name"] for d in manager_a.get("/api/v1/drivers/").json()["results"]] == ["Imran"]
    driver_client = client_for(driver_user)
    assert driver_client.get("/api/v1/vehicles/").status_code == 403
    assert AuditEvent.objects.filter(action__in=["driver.created", "vehicle.created"]).count() == 3
