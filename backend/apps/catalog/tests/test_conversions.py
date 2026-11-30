"""Unit conversions for representative building materials (section 7.2)."""

from decimal import Decimal as D

import pytest
from django.db import IntegrityError, transaction

from apps.catalog.models import UnitConversion
from apps.catalog.services import ConversionError, from_base, to_base, validate_quantity

pytestmark = pytest.mark.django_db


def base(materials, units, item, qty, unit):
    variant = materials[item]
    return to_base(variant.product, D(qty), units[unit])


@pytest.mark.parametrize(
    ("item", "qty", "unit", "expected", "base_unit"),
    [
        ("tile", "10", "box", "14.4000", "m2"),  # 10 boxes x 1.44 m²
        ("tile", "12.75", "m2", "12.7500", "m2"),  # fractional area in the base unit
        ("cement", "2.5", "t", "50.0000", "bag"),  # 2.5 t = 50 bags
        ("rebar", "3", "bundle", "319.6800", "kg"),
        ("rebar", "7", "pc", "74.5920", "kg"),
        ("rebar", "1.25", "t", "1250.0000", "kg"),
        ("cable", "3", "roll", "300.0000", "m"),
        ("cable", "42.5", "m", "42.5000", "m"),
        ("screw", "4", "box", "400.0000", "pc"),
        ("sand", "2.5", "t", "1.5625", "m3"),
        ("pipe", "5", "pc", "30.0000", "m"),
    ],
)
def test_to_base_is_exact_for_common_materials(
    materials, units, item, qty, unit, expected, base_unit
):
    result = base(materials, units, item, qty, unit)
    assert result.base_quantity == D(expected)
    assert result.base_unit_code == base_unit
    assert result.exact


def test_paint_gallons_round_half_up_and_flag_inexact(materials, units):
    """2 gal = 7.570824 l; stored at 4 places it is 7.5708 and flagged inexact."""
    result = base(materials, units, "paint", "2", "gal")
    assert result.factor == D("3.785412")
    assert result.base_quantity == D("7.5708")
    assert not result.exact


def test_from_base_tiles_to_boxes(materials, units):
    tile = materials["tile"].product
    assert from_base(tile, D("10.8"), units["box"]).quantity == D("7.5000")
    leftover = from_base(tile, D("10"), units["box"])  # 6.9444... boxes
    assert leftover.quantity == D("6.9444")
    assert not leftover.exact


def test_from_base_rebar_tonne_to_bars_is_not_whole(materials, units):
    result = from_base(materials["rebar"].product, D("1000"), units["pc"])
    assert result.quantity == D("93.8438")
    assert not result.exact


def test_base_unit_factor_is_one(materials, units):
    assert base(materials, units, "sand", "1", "m3").factor == D(1)


def test_unknown_unit_is_rejected(materials, units):
    with pytest.raises(ConversionError, match="cannot be measured in roll"):
        base(materials, units, "tile", "1", "roll")


def test_whole_number_units_reject_fractions(materials, units):
    with pytest.raises(ConversionError, match="whole numbers"):
        base(materials, units, "tile", "1.5", "box")
    with pytest.raises(ConversionError, match="whole numbers"):
        base(materials, units, "screw", "0.5", "pc")


def test_decimal_places_follow_the_unit(units):
    assert validate_quantity(D("12.75"), units["m2"]) == D("12.75")
    with pytest.raises(ConversionError, match="at most 2 decimal places"):
        validate_quantity(D("12.755"), units["m2"])
    assert validate_quantity(D("0.125"), units["t"]) == D("0.125")


def test_floats_zero_and_negative_quantities_are_rejected(units):
    with pytest.raises(ConversionError, match="not floats"):
        validate_quantity(1.5, units["m2"])
    with pytest.raises(ConversionError, match="greater than zero"):
        validate_quantity(D("0"), units["m2"])
    with pytest.raises(ConversionError, match="greater than zero"):
        validate_quantity(D("-1"), units["m2"])


def test_inactive_conversion_cannot_be_used(materials, units):
    UnitConversion.objects.filter(product=materials["cable"].product).update(is_active=False)
    with pytest.raises(ConversionError):
        base(materials, units, "cable", "1", "roll")


def test_purpose_flags(materials, units):
    UnitConversion.objects.filter(product=materials["cement"].product).update(can_sell=False)
    with pytest.raises(ConversionError, match="not sold in t"):
        to_base(materials["cement"].product, D("1"), units["t"], "sell")
    assert to_base(materials["cement"].product, D("1"), units["t"], "purchase").base_quantity == 20


def test_database_allows_one_active_conversion_per_unit(materials, units):
    product = materials["tile"].product
    with pytest.raises(IntegrityError), transaction.atomic():
        UnitConversion.objects.create(product=product, unit=units["box"], factor=D("1.08"))
    UnitConversion.objects.filter(product=product).update(is_active=False)
    UnitConversion.objects.create(product=product, unit=units["box"], factor=D("1.08"))


def test_database_rejects_zero_factor(materials, units):
    with pytest.raises(IntegrityError), transaction.atomic():
        UnitConversion.objects.create(
            product=materials["sand"].product, unit=units["kg"], factor=D("0")
        )
