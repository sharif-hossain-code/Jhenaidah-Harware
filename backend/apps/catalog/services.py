"""Unit conversion. The only place that turns a quantity in one unit into base units.

``1 <unit> = factor × <product.base_unit>``. Quantities are ``Decimal``. Results
are rounded to 4 decimal places (ROUND_HALF_UP) and report whether rounding
changed the value, so callers can refuse inexact stock movements.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Literal

from apps.core.decimals import q_quantity

from .models import Product, UnitConversion, UnitOfMeasure

Purpose = Literal["sell", "purchase"]


class ConversionError(ValueError):
    """The unit cannot be used for this product, or the quantity is invalid."""


@dataclass(frozen=True)
class ConvertedQuantity:
    quantity: Decimal  # in the requested unit
    unit_code: str
    factor: Decimal  # base units per one requested unit
    base_quantity: Decimal  # rounded to 4 places
    base_unit_code: str
    exact: bool  # False if rounding to 4 places changed the value


def conversion_factor(
    product: Product, unit: UnitOfMeasure, purpose: Purpose | None = None
) -> Decimal:
    """Base units in one ``unit`` of ``product``. The base unit itself is 1."""
    if unit.organization_id != product.organization_id:
        raise ConversionError("Unit does not belong to this organization.")
    if unit.pk == product.base_unit_id:
        return Decimal(1)
    conversion = UnitConversion.objects.filter(product=product, unit=unit, is_active=True).first()
    if conversion is None:
        raise ConversionError(f"{product.name} cannot be measured in {unit.code}.")
    if purpose == "sell" and not conversion.can_sell:
        raise ConversionError(f"{product.name} is not sold in {unit.code}.")
    if purpose == "purchase" and not conversion.can_purchase:
        raise ConversionError(f"{product.name} is not purchased in {unit.code}.")
    return conversion.factor


def validate_quantity(
    quantity: Decimal, unit: UnitOfMeasure, *, allow_zero: bool = False
) -> Decimal:
    """Check the quantity is a finite Decimal with no more places than the unit allows."""
    if not isinstance(quantity, Decimal):
        raise ConversionError("Quantities must be decimals, not floats.")
    try:
        if not quantity.is_finite():
            raise ConversionError("Quantity must be a number.")
    except InvalidOperation as exc:  # pragma: no cover - defensive
        raise ConversionError("Quantity must be a number.") from exc
    if quantity < 0 or (quantity == 0 and not allow_zero):
        raise ConversionError("Quantity must be greater than zero.")
    exponent = quantity.normalize().as_tuple().exponent
    places = -exponent if isinstance(exponent, int) and exponent < 0 else 0
    if places > unit.decimal_places:
        if unit.decimal_places == 0:
            raise ConversionError(f"Quantities in {unit.code} must be whole numbers.")
        raise ConversionError(
            f"Quantities in {unit.code} allow at most {unit.decimal_places} decimal places."
        )
    return quantity


def to_base(
    product: Product, quantity: Decimal, unit: UnitOfMeasure, purpose: Purpose | None = None
) -> ConvertedQuantity:
    validate_quantity(quantity, unit)
    factor = conversion_factor(product, unit, purpose)
    raw = quantity * factor
    base = q_quantity(raw)
    return ConvertedQuantity(
        quantity=quantity,
        unit_code=unit.code,
        factor=factor,
        base_quantity=base,
        base_unit_code=product.base_unit.code,
        exact=base == raw,
    )


def from_base(product: Product, base_quantity: Decimal, unit: UnitOfMeasure) -> ConvertedQuantity:
    """How many ``unit`` make ``base_quantity`` base units (e.g. 10.8 m² → 7.5 boxes)."""
    factor = conversion_factor(product, unit)
    raw = base_quantity / factor
    quantity = q_quantity(raw)
    return ConvertedQuantity(
        quantity=quantity,
        unit_code=unit.code,
        factor=factor,
        base_quantity=base_quantity,
        base_unit_code=product.base_unit.code,
        exact=quantity * factor == base_quantity,
    )
