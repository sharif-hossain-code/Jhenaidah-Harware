"""Phase 9: warranty. Eligibility uses the original sale and the policy that covered
the product that day; claims never cover more than was sold; serial-numbered items
are claimed by serial; repair, replace or reject, with a service history."""

import datetime
from decimal import Decimal as D

import pytest
from django.utils import timezone

from apps.audit.models import AuditEvent
from apps.catalog.models import Category, Tracking
from apps.inventory.models import SerialNumber, StockBalance, StockMovement
from apps.inventory.services import reconcile
from apps.sales.models import Sale
from apps.sales.tests.helpers import cash, checkout, line
from apps.warranty.models import WarrantyAssignment
from apps.warranty.services import add_months

pytestmark = pytest.mark.django_db
POLICIES = "/api/v1/warranty-policies/"
CLAIMS = "/api/v1/warranty-claims/"


@pytest.fixture
def drill(materials, stock_in, warehouse_a):
    """Screws stand in for a serial-numbered power tool."""
    screw = materials["screw"]
    screw.product.tracking = Tracking.SERIAL
    screw.product.category = Category.objects.create(
        organization=screw.product.organization, name="Power tools", slug="power-tools"
    )
    screw.product.save()
    stock_in(screw, warehouse_a, "3", "40", serials=["DR-1", "DR-2", "DR-3"])
    return screw


@pytest.fixture
def cement(materials, stock_in, warehouse_a):
    stock_in(materials["cement"], warehouse_a, "20", "14")
    return materials["cement"]


@pytest.fixture
def boss(owner, client_for):
    return client_for(owner)


@pytest.fixture
def policy(boss):
    def _make(code: str, months: int) -> dict:
        body = {"code": code, "name": f"{months} months", "duration_months": months,
                "terms": "Manufacturing faults only."}  # fmt: skip
        r = boss.post(POLICIES, body, format="json")
        assert r.status_code == 201, r.content
        return r.json()

    return _make


def error(r):
    return r.json()["error"]["code"]


@pytest.fixture
def sell(till, cashier, register_a):
    """``sell(variant, qty, serials)`` rings a cash sale up on one open till."""
    opened: list = []

    def _sell(variant, qty="1", serials=None):
        if not opened:
            opened.append(till(cashier, register_a))
        client, session = opened[0]
        cart = [line(variant, qty, **({"serials": serials} if serials else {}))]
        quote = client.post("/api/v1/sales/quote/", {"session": session["id"], "lines": cart},
                            format="json")  # fmt: skip
        r = checkout(client, session, cart, [cash(quote.json()["total"])],
                     customer_name="Ali Builder")  # fmt: skip
        assert r.status_code == 201, r.content
        return r.json()

    return _sell


def test_policies_are_fixed_and_coverage_follows_the_day_of_sale(
    boss, policy, drill, cement, sell, cashier, client_for, manager,
):  # fmt: skip
    one_year = policy("TOOLS-12", 12)
    # Only organization-wide policy managers create or assign policies.
    mgr = client_for(manager)
    assert mgr.post(POLICIES, {"code": "X", "name": "x", "duration_months": 1, "terms": "x"},
                    format="json").status_code == 403  # fmt: skip
    assert boss.post(POLICIES, {"code": "tools-12", "name": "dup", "duration_months": 3,
                                "terms": "x"}, format="json").status_code == 409  # fmt: skip
    # Policies cannot be edited (no update route).
    assert boss.patch(f"{POLICIES}{one_year['id']}/", {"duration_months": 24},
                      format="json").status_code in (403, 405)  # fmt: skip
    category = drill.product.category
    r = boss.post(f"{POLICIES}assign/", {"policy": one_year["id"], "category": str(category.pk)},
                  format="json")  # fmt: skip
    assert r.status_code == 201, r.content
    assert AuditEvent.objects.filter(action="warranty.assigned").exists()

    sold = sell(drill, serials=["DR-1"])
    # Later the product moves to a 3-month policy; the earlier sale keeps 12 months.
    short = policy("TOOLS-3", 3)
    move = {"policy": short["id"], "product": str(drill.product.pk)}
    assert boss.post(f"{POLICIES}assign/", move, format="json").status_code == 201
    later = sell(drill, serials=["DR-2"])
    cashier_client = client_for(cashier)
    first = cashier_client.get(f"{CLAIMS}coverage/", {"number": sold["number"]}).json()[0]
    second = cashier_client.get(f"{CLAIMS}coverage/", {"number": later["number"]}).json()[0]
    today = timezone.localdate()
    year, quarter = add_months(today, 12).isoformat(), add_months(today, 3).isoformat()
    assert (first["policy_code"], first["warranty_ends_on"]) == ("TOOLS-12", year)
    assert (second["policy_code"], second["warranty_ends_on"]) == ("TOOLS-3", quarter)
    assert first["covered"] and first["serials"] == ["DR-1"]
    # Cement's category has no policy: sold without a warranty.
    bag = sell(cement)
    row = cashier_client.get(f"{CLAIMS}coverage/", {"number": bag["number"]}).json()[0]
    assert row["policy_code"] is None and not row["covered"]
    refused = cashier_client.post(CLAIMS, {"source_number": bag["number"], "line": row["line"],
                                           "problem": "Hardened"}, format="json")  # fmt: skip
    assert refused.status_code == 409 and error(refused) == "no_warranty"
    assert WarrantyAssignment.objects.filter(valid_to__isnull=True).count() == 2


def test_a_claim_is_inspected_decided_and_replaced_from_stock(
    boss, policy, drill, sell, cashier, client_for, manager, warehouse_a, org,
):  # fmt: skip
    p = policy("TOOLS-12", 12)
    boss.post(f"{POLICIES}assign/", {"policy": p["id"], "product": str(drill.product.pk)},
              format="json")  # fmt: skip
    sold = sell(drill, serials=["DR-1"])
    desk, mgr = client_for(cashier), client_for(manager)
    row = desk.get(f"{CLAIMS}coverage/", {"number": sold["number"]}).json()[0]
    body = {"source_number": sold["number"], "line": row["line"], "problem": "Motor stops"}
    # A serial-numbered item is claimed by its serial, and only one sold on that line.
    assert error(desk.post(CLAIMS, body, format="json")) == "serial_required"
    wrong = desk.post(CLAIMS, {**body, "serial": "DR-2"}, format="json")
    assert wrong.status_code == 409 and error(wrong) == "serial_not_sold"
    r = desk.post(CLAIMS, {**body, "serial": "dr-1"}, format="json")
    assert r.status_code == 201, r.content
    claim = r.json()
    assert (claim["status"], claim["serial_number"], claim["number"][:3]) == ("received", "DR-1",
                                                                              "WC-")  # fmt: skip
    assert claim["policy_snapshot"]["duration_months"] == 12
    assert claim["customer_name"] == "Ali Builder"
    again = desk.post(CLAIMS, {**body, "serial": "DR-1"}, format="json")
    assert again.status_code == 409  # one open claim per serial, and the line is used up

    one = f"{CLAIMS}{claim['id']}/"
    assert mgr.post(f"{one}decide/", {"decision": "repair"}).status_code == 409  # not inspected
    assert error(desk.post(f"{one}inspect/", {"note": ""})) == "note_required"
    assert desk.post(f"{one}inspect/", {"note": "Burnt armature"}).json()["status"] == "inspected"
    # Only someone with warranty.approve decides.
    assert desk.post(f"{one}decide/", {"decision": "replace"}).status_code == 403
    assert error(mgr.post(f"{one}decide/", {"decision": "reject"})) == "reason_required"
    assert mgr.post(f"{one}decide/", {"decision": "replace"}).json()["status"] == "replace"

    # Replacing issues another serial-numbered unit from stock, at cost.
    done = desk.post(f"{one}complete/", {"warehouse": str(warehouse_a.pk), "serial": "DR-9"})
    assert done.status_code == 409 and error(done) == "serial_not_in_stock"
    done = desk.post(f"{one}complete/", {"warehouse": str(warehouse_a.pk), "serial": "DR-3",
                                         "note": "Swapped at the counter"})  # fmt: skip
    assert done.status_code == 200, done.content
    result = done.json()
    assert (result["status"], result["replacement_serial"]) == ("completed", "DR-3")
    assert SerialNumber.objects.get(serial="DR-3").status == "issued"
    move = StockMovement.objects.get(document_type="warranty_claim")
    assert (move.movement_type, move.quantity, move.value) == ("sales_issue", -1, D("-40"))
    assert [h["action"] for h in result["history"]] == ["received", "inspected", "replace",
                                                        "completed"]  # fmt: skip
    for action in ("created", "inspected", "replace", "completed"):
        assert AuditEvent.objects.filter(action=f"warranty_claim.{action}").exists()
    assert reconcile(org.pk) == []


def test_claims_respect_quantity_period_and_branch(
    boss, policy, cement, sell, cashier, client_for, manager, make_user, role,
    branch_b,
):  # fmt: skip
    p = policy("BAG-1", 1)
    boss.post(f"{POLICIES}assign/", {"policy": p["id"], "product": str(cement.product.pk)},
              format="json")  # fmt: skip
    sold = sell(cement, qty="2")
    desk, mgr = client_for(cashier), client_for(manager)
    row = desk.get(f"{CLAIMS}coverage/", {"number": sold["number"]}).json()[0]
    body = {"source_number": sold["number"], "line": row["line"], "problem": "Wet bags"}
    over = desk.post(CLAIMS, {**body, "quantity": "3"}, format="json")
    assert over.status_code == 409 and error(over) == "over_claimed"
    first = desk.post(CLAIMS, {**body, "quantity": "2"}, format="json").json()
    # A rejected claim frees the quantity again.
    desk.post(f"{CLAIMS}{first['id']}/inspect/", {"note": "Stored outside"})
    no = {"decision": "reject", "reason": "Water damage is not covered"}
    r = mgr.post(f"{CLAIMS}{first['id']}/decide/", no)
    assert r.json()["status"] == "rejected"
    assert desk.post(CLAIMS, {**body, "quantity": "1"}, format="json").status_code == 201
    # Another branch's staff see neither the sale nor its claims.
    other = client_for(make_user("other", (role("Branch Manager"), branch_b)))
    assert other.get(f"{CLAIMS}coverage/", {"number": sold["number"]}).json() == []
    assert other.get(CLAIMS).json()["results"] == []
    assert other.post(CLAIMS, body, format="json").status_code == 400
    # After the policy's period, the claim is refused.
    WarrantyAssignment.objects.update(valid_from=timezone.now() - datetime.timedelta(days=90))
    Sale.objects.filter(number=sold["number"]).update(
        completed_at=timezone.now() - datetime.timedelta(days=45)
    )
    late = desk.post(CLAIMS, {**body, "quantity": "1"}, format="json")
    assert late.status_code == 409 and error(late) == "out_of_warranty"
    assert StockBalance.objects.filter(variant=cement).exists()
