"""Decimal conventions. Money and quantities are never floats (section 1.1).

- Quantities: 18 digits, 4 decimal places (e.g. 1.4400 m², 0.0250 t).
- Unit prices and costs: 16 digits, 4 decimal places (wholesale unit prices
  can need sub-dirham precision).
- Line and document totals: rounded to 2 decimal places (QAR has 100 dirhams).
- Unit conversion factors: 18 digits, 6 decimal places.
"""

from decimal import ROUND_HALF_UP, Decimal

from django.db import models

QUANTITY_PLACES = Decimal("0.0001")
PRICE_PLACES = Decimal("0.0001")
MONEY_PLACES = Decimal("0.01")
FACTOR_PLACES = Decimal("0.000001")


def QuantityField(**kwargs: object) -> models.DecimalField:  # noqa: N802
    return models.DecimalField(max_digits=18, decimal_places=4, **kwargs)  # type: ignore[arg-type]


def PriceField(**kwargs: object) -> models.DecimalField:  # noqa: N802
    return models.DecimalField(max_digits=16, decimal_places=4, **kwargs)  # type: ignore[arg-type]


def AmountField(**kwargs: object) -> models.DecimalField:  # noqa: N802
    """Money that changes hands (totals, payments, cash counts): 2 decimal places."""
    return models.DecimalField(max_digits=14, decimal_places=2, **kwargs)  # type: ignore[arg-type]


def FactorField(**kwargs: object) -> models.DecimalField:  # noqa: N802
    return models.DecimalField(max_digits=18, decimal_places=6, **kwargs)  # type: ignore[arg-type]


def q_quantity(value: Decimal) -> Decimal:
    return value.quantize(QUANTITY_PLACES, rounding=ROUND_HALF_UP)


def q_price(value: Decimal) -> Decimal:
    return value.quantize(PRICE_PLACES, rounding=ROUND_HALF_UP)


def q_money(value: Decimal) -> Decimal:
    return value.quantize(MONEY_PLACES, rounding=ROUND_HALF_UP)
