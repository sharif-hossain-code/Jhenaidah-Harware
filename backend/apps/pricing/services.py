"""The pricing engine. Every price the system charges comes from ``resolve_price``.

Resolution order (first match wins, ADR-0006):

1. A ``customer`` list for this customer.
2. A ``customer_group`` list for the customer's group.
3. A list of the customer's price type (``retail`` or ``wholesale``; ``retail``
   when there is no customer).
4. The variant's reference price for that price type.
5. For wholesale customers only: retail lists, then the retail reference price.

Within one step, lists for the requested branch beat organization-wide lists,
then higher ``priority`` wins, then the lower ``code``. A list matches only if it
is active, inside its validity dates, in the organization's currency, and has a
line for the variant: first a line in the requested unit, otherwise a line in
the base unit (multiplied by the conversion factor). Among a list's lines the
highest ``min_quantity`` not above the quantity applies (quantity breaks).

Afterwards the cheapest matching ``promotion`` applies if it is lower.

A manual price differs from the resolved price only with ``sales.discount`` in
the branch, and goes below the minimum price only with
``pricing.override_minimum`` as well. Refused overrides are audited.
"""

from __future__ import annotations

import datetime
from dataclasses import asdict, dataclass
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from apps.access.services import has_permission
from apps.audit.services import record_event
from apps.catalog.models import ProductVariant, UnitOfMeasure
from apps.catalog.services import ConversionError, conversion_factor, validate_quantity
from apps.core.decimals import q_money, q_price, q_quantity
from apps.customers.models import Customer, PriceType
from apps.organizations.models import Branch

from .models import PriceList, PriceListKind, PriceListLine


class PricingError(ValueError):
    """No price can be given (unknown unit, archived product, no price set)."""


class PriceOverrideDenied(PermissionDenied):
    default_code = "price_override_denied"


@dataclass(frozen=True)
class PriceQuote:
    """An immutable result. ``as_snapshot()`` is what a finalized document stores."""

    variant_id: str
    sku: str
    product_name: str
    unit_id: str
    unit_code: str
    quantity: Decimal
    factor: Decimal
    base_quantity: Decimal
    currency: str
    resolved_unit_price: Decimal  # before any manual override
    unit_price: Decimal  # what is charged per unit
    minimum_unit_price: Decimal | None
    line_total: Decimal
    # customer, customer_group, retail, wholesale, promotion, reference_retail, reference_wholesale
    source: str
    price_list_id: str | None
    price_list_code: str | None
    price_list_line_id: str | None
    quantity_break: Decimal | None
    overridden: bool
    price_date: datetime.date
    customer_id: str | None
    branch_id: str | None

    def as_snapshot(self) -> dict[str, Any]:
        """A plain JSON-ready copy. Decimals become strings so nothing is lost."""
        out: dict[str, Any] = {}
        for key, value in asdict(self).items():
            if isinstance(value, Decimal):
                out[key] = str(value)
            elif isinstance(value, datetime.date):
                out[key] = value.isoformat()
            else:
                out[key] = value
        return out


@dataclass(frozen=True)
class _Match:
    unit_price: Decimal
    source: str
    price_list: PriceList | None = None
    line: PriceListLine | None = None


def business_today() -> datetime.date:
    return timezone.now().astimezone(ZoneInfo(settings.BUSINESS_TIME_ZONE)).date()


def _valid_lists(org_id: Any, currency: str, on_date: datetime.date, branch: Branch | None) -> Any:
    qs = PriceList.objects.filter(organization_id=org_id, is_active=True, currency=currency)
    qs = qs.filter(Q(valid_from__isnull=True) | Q(valid_from__lte=on_date))
    qs = qs.filter(Q(valid_to__isnull=True) | Q(valid_to__gte=on_date))
    if branch is not None:
        qs = qs.filter(Q(branch__isnull=True) | Q(branch=branch))
    else:
        qs = qs.filter(branch__isnull=True)
    return qs


@dataclass(frozen=True)
class PriceContext:
    """Price lists valid for one branch and day, with their lines for a set of variants."""

    lists: list[PriceList]
    lines: dict[Any, list[PriceListLine]]


def price_context(
    org_id: Any,
    currency: str,
    branch: Branch | None,
    variant_ids: list[Any],
    on_date: datetime.date | None = None,
) -> PriceContext:
    lists = list(_valid_lists(org_id, currency, on_date or business_today(), branch))
    lines: dict[Any, list[PriceListLine]] = {}
    for line in PriceListLine.objects.filter(
        price_list_id__in=[pl.pk for pl in lists], variant_id__in=variant_ids
    ):
        lines.setdefault(line.variant_id, []).append(line)
    return PriceContext(lists=lists, lines=lines)


def _ordered(lists: list[PriceList], branch: Branch | None) -> list[PriceList]:
    def key(pl: PriceList) -> tuple[int, int, str]:
        specific = 0 if branch is not None and pl.branch_id == branch.pk else 1
        return (specific, -pl.priority, pl.code.upper())

    return sorted(lists, key=key)


def _best_line(
    lines: list[PriceListLine],
    unit: UnitOfMeasure,
    base_unit_id: Any,
    quantity: Decimal,
    base_quantity: Decimal,
    factor: Decimal,
) -> tuple[PriceListLine, Decimal] | None:
    """The applicable line and the unit price it gives in the requested unit."""
    in_unit = [ln for ln in lines if ln.unit_id == unit.pk and ln.min_quantity <= quantity]
    if in_unit:
        line = max(in_unit, key=lambda ln: ln.min_quantity)
        return line, line.price
    if unit.pk != base_unit_id:
        in_base = [
            ln for ln in lines if ln.unit_id == base_unit_id and ln.min_quantity <= base_quantity
        ]
        if in_base:
            line = max(in_base, key=lambda ln: ln.min_quantity)
            return line, q_price(line.price * factor)
    return None


def _first_match(
    lists: list[PriceList],
    lines_by_list: dict[Any, list[PriceListLine]],
    source: str,
    **line_args: Any,
) -> _Match | None:
    for pl in lists:
        found = _best_line(lines_by_list.get(pl.pk, []), **line_args)
        if found is not None:
            line, price = found
            return _Match(unit_price=price, source=source, price_list=pl, line=line)
    return None


def resolve_price(
    variant: ProductVariant,
    *,
    quantity: Decimal,
    unit: UnitOfMeasure | None = None,
    branch: Branch | None = None,
    customer: Customer | None = None,
    on_date: datetime.date | None = None,
    requested_unit_price: Decimal | None = None,
    user: Any = None,
    request: Any = None,
    context: PriceContext | None = None,
) -> PriceQuote:
    """``context`` (from ``price_context``) prices many variants with two queries in all
    instead of two per variant; it must be built for the same branch and day."""
    product = variant.product
    org_id = variant.organization_id
    unit = unit or product.base_unit
    for obj, label in ((branch, "Branch"), (customer, "Customer")):
        if obj is not None and obj.organization_id != org_id:
            raise PricingError(f"{label} does not belong to this organization.")
    if not (variant.is_active and product.is_active):
        raise PricingError(f"{variant.sku} is archived and cannot be priced.")
    if customer is not None and not customer.is_active:
        raise PricingError("This customer is inactive.")

    try:
        validate_quantity(quantity, unit)
        factor = conversion_factor(product, unit, "sell")
    except ConversionError as exc:
        raise PricingError(str(exc)) from exc
    base_quantity = q_quantity(quantity * factor)
    on_date = on_date or business_today()
    currency = variant.organization.currency

    if context is not None:
        candidate_lists = context.lists
        variant_lines: Any = context.lines.get(variant.pk, [])
    else:
        candidate_lists = list(_valid_lists(org_id, currency, on_date, branch))
        variant_lines = PriceListLine.objects.filter(
            price_list_id__in=[pl.pk for pl in candidate_lists], variant=variant
        )
    lines_by_list: dict[Any, list[PriceListLine]] = {}
    for line in variant_lines:
        lines_by_list.setdefault(line.price_list_id, []).append(line)
    line_args: dict[str, Any] = {
        "unit": unit,
        "base_unit_id": product.base_unit_id,
        "quantity": quantity,
        "base_quantity": base_quantity,
        "factor": factor,
    }

    def lists_of(kind: str, **filters: Any) -> list[PriceList]:
        chosen = [
            pl
            for pl in candidate_lists
            if pl.kind == kind and all(getattr(pl, k) == v for k, v in filters.items())
        ]
        return _ordered(chosen, branch)

    def reference(field: str) -> _Match | None:
        value = getattr(variant, field)
        if value is None:
            return None
        return _Match(unit_price=q_price(value * factor), source=f"reference_{field[:-6]}")

    price_type = customer.effective_price_type if customer is not None else PriceType.RETAIL
    steps: list[Any] = []
    if customer is not None:
        steps.append(
            lambda: _first_match(
                lists_of("customer", customer_id=customer.pk),
                lines_by_list,
                "customer",
                **line_args,
            )
        )
        if customer.group_id:
            steps.append(
                lambda: _first_match(
                    lists_of("customer_group", customer_group_id=customer.group_id),
                    lines_by_list,
                    "customer_group",
                    **line_args,
                )
            )
    steps.append(lambda: _first_match(lists_of(price_type), lines_by_list, price_type, **line_args))
    steps.append(lambda: reference(f"{price_type}_price"))
    if price_type == PriceType.WHOLESALE:
        steps.append(lambda: _first_match(lists_of("retail"), lines_by_list, "retail", **line_args))
        steps.append(lambda: reference("retail_price"))

    match: _Match | None = None
    for step in steps:
        match = step()
        if match is not None:
            break
    if match is None:
        raise PricingError(f"No price is set for {variant.sku} in {unit.code}.")

    # Promotions: the cheapest applicable one, only when it lowers the price.
    group_id = customer.group_id if customer is not None else None
    promos = [
        pl
        for pl in candidate_lists
        if pl.kind == PriceListKind.PROMOTION
        and (pl.customer_group_id is None or pl.customer_group_id == group_id)
    ]
    best_promo: _Match | None = None
    for pl in _ordered(promos, branch):
        found = _best_line(lines_by_list.get(pl.pk, []), **line_args)
        if found is not None and (best_promo is None or found[1] < best_promo.unit_price):
            best_promo = _Match(
                unit_price=found[1], source="promotion", price_list=pl, line=found[0]
            )
    if best_promo is not None and best_promo.unit_price < match.unit_price:
        match = best_promo

    minimum = q_price(variant.minimum_price * factor) if variant.minimum_price is not None else None
    unit_price = match.unit_price
    overridden = False
    if requested_unit_price is not None:
        requested = q_price(requested_unit_price)
        if requested < 0:
            raise PricingError("A price cannot be negative.")
        if requested != match.unit_price:
            _authorize_override(
                user, branch, variant=variant, unit=unit, quantity=quantity,
                resolved=match.unit_price, requested=requested, minimum=minimum, request=request,
            )  # fmt: skip
            unit_price = requested
            overridden = True

    return PriceQuote(
        variant_id=str(variant.pk),
        sku=variant.sku,
        product_name=variant.display_name,
        unit_id=str(unit.pk),
        unit_code=unit.code,
        quantity=quantity,
        factor=factor,
        base_quantity=base_quantity,
        currency=currency,
        resolved_unit_price=match.unit_price,
        unit_price=unit_price,
        minimum_unit_price=minimum,
        line_total=q_money(unit_price * quantity),
        source=match.source,
        price_list_id=str(match.price_list.pk) if match.price_list else None,
        price_list_code=match.price_list.code if match.price_list else None,
        price_list_line_id=str(match.line.pk) if match.line else None,
        quantity_break=match.line.min_quantity if match.line else None,
        overridden=overridden,
        price_date=on_date,
        customer_id=str(customer.pk) if customer is not None else None,
        branch_id=str(branch.pk) if branch is not None else None,
    )


def _authorize_override(
    user: Any,
    branch: Branch | None,
    *,
    variant: ProductVariant,
    unit: UnitOfMeasure,
    quantity: Decimal,
    resolved: Decimal,
    requested: Decimal,
    minimum: Decimal | None,
    request: Any,
) -> None:
    reason = ""
    if user is None or not has_permission(user, "sales.discount", branch=branch):
        reason = "You are not allowed to change prices here."
    elif (
        minimum is not None
        and requested < minimum
        and not has_permission(user, "pricing.override_minimum", branch=branch)
    ):
        reason = "This price is below the minimum selling price."
    if not reason:
        return
    record_event(
        "pricing.override_rejected",
        actor=user,
        organization_id=variant.organization_id,
        branch_id=branch.pk if branch is not None else None,
        entity=variant,
        request=request,
        metadata={
            "sku": variant.sku,
            "unit": unit.code,
            "quantity": str(quantity),
            "resolved_unit_price": str(resolved),
            "requested_unit_price": str(requested),
            "minimum_unit_price": str(minimum) if minimum is not None else None,
            "reason": reason,
        },
    )
    raise PriceOverrideDenied(reason)
