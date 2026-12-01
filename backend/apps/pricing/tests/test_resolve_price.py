"""The pricing engine: resolution order, quantity breaks, dates, branches, promotions,
snapshots and authorized overrides."""

import datetime
from decimal import Decimal as D

import pytest
from rest_framework.exceptions import PermissionDenied

from apps.access.models import Role
from apps.audit.models import AuditEvent
from apps.customers.models import Customer, CustomerGroup, CustomerType, PriceType
from apps.pricing.models import PriceList, PriceListLine
from apps.pricing.services import PriceOverrideDenied, PricingError, resolve_price

pytestmark = pytest.mark.django_db

TODAY = datetime.date(2026, 11, 30)


@pytest.fixture
def tile(materials):
    return materials["tile"]  # base m2, 1 box = 1.44 m2; reference retail 35, wholesale 30, min 28


@pytest.fixture
def make_list(org):
    def _make(code, kind="retail", lines=(), **fields):
        price_list = PriceList.objects.create(
            organization=org, code=code, name=code, kind=kind, **fields
        )
        for variant, unit, min_qty, price in lines:
            PriceListLine.objects.create(
                price_list=price_list, variant=variant, unit=unit,
                min_quantity=D(min_qty), price=D(price),
            )  # fmt: skip
        return price_list

    return _make


@pytest.fixture
def contractors(org):
    return CustomerGroup.objects.create(
        organization=org, code="CONTR", name="Contractors", price_type=PriceType.WHOLESALE
    )


@pytest.fixture
def contractor(org, contractors):
    return Customer.objects.create(
        organization=org, code="C001", name="Al Noor Contracting",
        customer_type=CustomerType.CONTRACTOR, group=contractors,
    )  # fmt: skip


def quote(variant, qty="1", **kwargs):
    kwargs.setdefault("on_date", TODAY)
    return resolve_price(variant, quantity=D(qty), **kwargs)


# --- Basic resolution ------------------------------------------------------------


def test_reference_price_is_the_fallback(tile, units):
    result = quote(tile, "12.5")
    assert result.source == "reference_retail"
    assert result.unit_price == D("35.0000")
    assert result.line_total == D("437.50")
    boxes = quote(tile, "3", unit=units["box"])
    assert boxes.unit_price == D("50.4000")  # 35 x 1.44
    assert boxes.base_quantity == D("4.3200")
    assert boxes.line_total == D("151.20")


def test_no_price_at_all_is_an_error(org, units):
    from conftest import make_item

    item = make_item(org, units, "NOPRICE", "Unpriced", "pc")
    with pytest.raises(PricingError, match="No price is set"):
        quote(item)


def test_retail_list_beats_reference_and_unit_lines_beat_converted_base_lines(
    tile, units, make_list
):
    make_list("RETAIL", lines=[(tile, units["m2"], "0", "34"), (tile, units["box"], "0", "48")])
    assert quote(tile).unit_price == D("34.0000")
    by_box = quote(tile, "2", unit=units["box"])
    assert by_box.unit_price == D("48.0000")  # the box line, not 34 x 1.44
    assert by_box.source == "retail" and by_box.price_list_code == "RETAIL"


def test_base_unit_line_is_converted_when_no_unit_line(tile, units, make_list):
    make_list("RETAIL", lines=[(tile, units["m2"], "0", "33.3333")])
    assert quote(tile, "1", unit=units["box"]).unit_price == D(
        "48.0000"
    )  # 33.3333 x 1.44 = 47.99995


def test_quantity_breaks_pick_the_highest_threshold_reached(tile, units, make_list):
    make_list(
        "RETAIL",
        lines=[
            (tile, units["m2"], "0", "34"),
            (tile, units["m2"], "100", "32"),
            (tile, units["m2"], "500", "30.5"),
        ],
    )
    assert quote(tile, "99.99").unit_price == D("34")
    assert quote(tile, "100").unit_price == D("32")
    assert quote(tile, "100").quantity_break == D("100")
    assert quote(tile, "750").unit_price == D("30.5")
    # Base-unit breaks also apply to quantities entered in boxes (70 boxes = 100.8 m2).
    assert quote(tile, "70", unit=units["box"]).unit_price == D("46.0800")  # 32 x 1.44


def test_a_list_without_a_line_for_the_quantity_is_skipped(tile, units, make_list):
    make_list("BULK", lines=[(tile, units["m2"], "100", "31")], priority=10)
    make_list("RETAIL", lines=[(tile, units["m2"], "0", "34")])
    assert quote(tile, "5").price_list_code == "RETAIL"
    assert quote(tile, "150").price_list_code == "BULK"


# --- Validity, branches and determinism -----------------------------------------


def test_validity_dates_are_inclusive(tile, units, make_list):
    make_list(
        "WINTER",
        lines=[(tile, units["m2"], "0", "31")],
        valid_from=datetime.date(2026, 12, 1),
        valid_to=datetime.date(2026, 12, 31),
        priority=5,
    )
    make_list("RETAIL", lines=[(tile, units["m2"], "0", "34")])
    assert quote(tile, on_date=datetime.date(2026, 11, 30)).unit_price == D("34")
    assert quote(tile, on_date=datetime.date(2026, 12, 1)).unit_price == D("31")
    assert quote(tile, on_date=datetime.date(2026, 12, 31)).unit_price == D("31")
    assert quote(tile, on_date=datetime.date(2027, 1, 1)).unit_price == D("34")


def test_inactive_lists_and_other_currencies_are_ignored(tile, units, make_list):
    make_list("OLD", lines=[(tile, units["m2"], "0", "20")], is_active=False, priority=9)
    make_list("USD", lines=[(tile, units["m2"], "0", "9")], currency="USD", priority=9)
    assert quote(tile).source == "reference_retail"


def test_branch_list_beats_organization_list_only_in_that_branch(
    tile, units, make_list, branch_a, branch_b
):
    make_list("RETAIL", lines=[(tile, units["m2"], "0", "34")], priority=100)
    make_list("RETAIL-A", lines=[(tile, units["m2"], "0", "33")], branch=branch_a)
    assert quote(tile, branch=branch_a).unit_price == D("33")
    assert quote(tile, branch=branch_b).unit_price == D("34")
    assert quote(tile).unit_price == D("34")  # no branch: organization-wide lists only


def test_priority_then_code_breaks_ties(tile, units, make_list):
    make_list("B-LIST", lines=[(tile, units["m2"], "0", "34")], priority=1)
    make_list("A-LIST", lines=[(tile, units["m2"], "0", "33")], priority=1)
    make_list("LOW", lines=[(tile, units["m2"], "0", "10")], priority=0)
    results = {quote(tile).price_list_code for _ in range(5)}
    assert results == {"A-LIST"}


def test_archived_items_and_inactive_customers_cannot_be_priced(tile, contractor):
    tile.product.is_active = False
    tile.product.save()
    with pytest.raises(PricingError, match="archived"):
        quote(tile)
    tile.product.is_active = True
    tile.product.save()
    contractor.is_active = False
    contractor.save()
    with pytest.raises(PricingError, match="inactive"):
        quote(tile, customer=contractor)


def test_other_organization_branch_is_rejected(tile, other_branch):
    with pytest.raises(PricingError, match="organization"):
        quote(tile, branch=other_branch)


# --- Customers -------------------------------------------------------------------


def test_customer_then_group_then_price_type(org, tile, units, make_list, contractor, contractors):
    make_list("RETAIL", lines=[(tile, units["m2"], "0", "34")])
    make_list("WHOLESALE", kind="wholesale", lines=[(tile, units["m2"], "0", "31")])
    # Wholesale customer without group or own list: wholesale list.
    other = Customer.objects.create(
        organization=org, code="W1", name="Trader", customer_type="wholesale"
    )
    assert quote(tile, customer=other).source == "wholesale"
    # Group list beats price type.
    make_list("CONTR", kind="customer_group", customer_group=contractors,
              lines=[(tile, units["m2"], "0", "30")])  # fmt: skip
    assert quote(tile, customer=contractor).unit_price == D("30")
    assert quote(tile, customer=contractor).source == "customer_group"
    # Customer-specific list beats everything.
    make_list("C001", kind="customer", customer=contractor,
              lines=[(tile, units["m2"], "0", "29.25")])  # fmt: skip
    assert quote(tile, customer=contractor).unit_price == D("29.25")
    assert quote(tile, customer=contractor).source == "customer"
    # A walk-in (no customer) still pays retail.
    assert quote(tile).unit_price == D("34")


def test_wholesale_falls_back_to_wholesale_reference_then_retail(org, materials, units, make_list):
    trader = Customer.objects.create(
        organization=org, code="W1", name="Trader", customer_type="wholesale"
    )
    tile, cement = materials["tile"], materials["cement"]
    assert quote(tile, customer=trader).source == "reference_wholesale"
    assert quote(tile, customer=trader).unit_price == D("30")
    # Cement has no wholesale price: a retail list is used, then the retail reference.
    assert quote(cement, customer=trader).source == "reference_retail"
    make_list("RETAIL", lines=[(cement, units["bag"], "0", "18")])
    assert quote(cement, customer=trader).source == "retail"


def test_customer_price_type_override(org, tile, contractors):
    retail_contractor = Customer.objects.create(
        organization=org, code="C2", name="Small contractor", group=contractors,
        price_type=PriceType.RETAIL,
    )  # fmt: skip
    assert quote(tile, customer=retail_contractor).source == "reference_retail"


# --- Promotions ------------------------------------------------------------------


def test_promotion_applies_only_when_cheaper(tile, units, make_list, contractor, contractors):
    make_list("RETAIL", lines=[(tile, units["m2"], "0", "34")])
    make_list("NATIONAL-DAY", kind="promotion", lines=[(tile, units["m2"], "0", "32")],
              valid_from=TODAY, valid_to=TODAY)  # fmt: skip
    promo = quote(tile)
    assert promo.unit_price == D("32") and promo.source == "promotion"
    # The contractor's own price (29.25) is lower, so the promotion does not apply.
    make_list("C001", kind="customer", customer=contractor,
              lines=[(tile, units["m2"], "0", "29.25")])  # fmt: skip
    assert quote(tile, customer=contractor).source == "customer"
    # Promotions end with their validity window.
    assert quote(tile, on_date=TODAY + datetime.timedelta(days=1)).source == "retail"


def test_group_promotion_is_only_for_that_group(
    org, tile, units, make_list, contractor, contractors
):
    make_list("CONTR-PROMO", kind="promotion", customer_group=contractors,
              lines=[(tile, units["m2"], "0", "25")])  # fmt: skip
    assert quote(tile, customer=contractor).unit_price == D("25")
    assert quote(tile).unit_price == D("35")


# --- Snapshots -------------------------------------------------------------------


def test_snapshot_is_unaffected_by_later_price_changes(tile, units, make_list):
    price_list = make_list("RETAIL", lines=[(tile, units["box"], "0", "48")])
    snapshot = quote(tile, "10", unit=units["box"]).as_snapshot()
    assert snapshot["unit_price"] == "48.0000"
    assert snapshot["line_total"] == "480.00"
    assert snapshot["factor"] == "1.440000"

    # Prices, the reference price and the pack size all change afterwards.
    PriceListLine.objects.filter(price_list=price_list).update(price=D("52"))
    tile.retail_price = D("40")
    tile.save()
    from apps.catalog.models import UnitConversion

    UnitConversion.objects.filter(product=tile.product).update(is_active=False)
    UnitConversion.objects.create(product=tile.product, unit=units["box"], factor=D("1.08"))

    assert snapshot["unit_price"] == "48.0000"
    assert snapshot["factor"] == "1.440000"
    assert snapshot["base_quantity"] == "14.4000"
    fresh = quote(tile, "10", unit=units["box"])
    assert fresh.unit_price == D("52") and fresh.factor == D("1.08")


def test_snapshot_is_json_ready(tile):
    import json

    snapshot = quote(tile, "2").as_snapshot()
    assert json.loads(json.dumps(snapshot)) == snapshot
    assert snapshot["currency"] == "QAR"
    assert snapshot["price_date"] == "2026-11-30"


# --- Manual overrides ------------------------------------------------------------


@pytest.fixture
def cashier(org, make_user, branch_a):
    return make_user("cashier", (Role.objects.get(organization=org, name="Cashier"), branch_a))


@pytest.fixture
def manager(org, make_user, branch_a):
    return make_user(
        "manager", (Role.objects.get(organization=org, name="Branch Manager"), branch_a)
    )


def test_override_without_discount_permission_is_rejected_and_audited(tile, cashier, branch_a):
    with pytest.raises(PriceOverrideDenied):
        quote(tile, "10", branch=branch_a, user=cashier, requested_unit_price=D("33"))
    event = AuditEvent.objects.get(action="pricing.override_rejected")
    assert event.actor == cashier
    assert event.branch_id == branch_a.id
    assert event.metadata["requested_unit_price"] == "33.0000"
    assert event.metadata["resolved_unit_price"] == "35.0000"
    assert event.metadata["sku"] == "TILE-6060-BG"


def test_same_price_is_not_an_override(tile, cashier, branch_a):
    result = quote(tile, branch=branch_a, user=cashier, requested_unit_price=D("35"))
    assert result.overridden is False
    assert not AuditEvent.objects.exists()


def test_discount_permission_allows_override_above_minimum(tile, manager, branch_a):
    result = quote(tile, "10", branch=branch_a, user=manager, requested_unit_price=D("30"))
    assert result.overridden and result.unit_price == D("30")
    assert result.resolved_unit_price == D("35")
    assert result.line_total == D("300.00")


def test_below_minimum_needs_override_minimum(tile, manager, branch_a, make_role, make_user):
    with pytest.raises(PriceOverrideDenied, match="minimum"):
        quote(tile, branch=branch_a, user=manager, requested_unit_price=D("27.99"))
    assert (
        AuditEvent.objects.get(action="pricing.override_rejected").metadata["minimum_unit_price"]
        == "28.0000"
    )
    senior = make_user(
        "senior", (make_role("sales.discount", "pricing.override_minimum", name="Senior"), branch_a)
    )
    assert quote(tile, branch=branch_a, user=senior, requested_unit_price=D("25")).unit_price == D(
        "25"
    )


def test_minimum_is_converted_to_the_sale_unit(tile, units, manager, branch_a):
    # Minimum is 28/m2 = 40.32/box.
    ok = quote(
        tile, unit=units["box"], branch=branch_a, user=manager, requested_unit_price=D("40.32")
    )
    assert ok.minimum_unit_price == D("40.3200")
    with pytest.raises(PriceOverrideDenied):
        quote(
            tile, unit=units["box"], branch=branch_a, user=manager, requested_unit_price=D("40.31")
        )


def test_discount_permission_is_per_branch(tile, manager, branch_b):
    with pytest.raises(PermissionDenied):
        quote(tile, branch=branch_b, user=manager, requested_unit_price=D("30"))


def test_override_without_a_user_is_rejected(tile):
    with pytest.raises(PriceOverrideDenied):
        quote(tile, requested_unit_price=D("1"))
