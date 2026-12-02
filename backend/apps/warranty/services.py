"""Warranty policies, coverage and claims (Phase 9). See ADR-0014.

- A claim starts from the original sale (till receipt, online order or invoice on
  account) and one of its lines. The purchase date is when the goods were handed
  over; the policy is the one that covered the product on that day.
- Policies do not change once created, and a claim keeps a snapshot of the policy's
  terms, so eligibility never depends on later edits.
- A claim cannot cover more units than were sold and kept (less returns, credits and
  other open claims). A serial-tracked item needs its serial number, and the serial
  must be one sold on that line when the sale recorded serials.
- Received, then inspected, then decided by someone with ``warranty.approve``:
  repair, replace or reject (with a reason). Completing a replacement issues a unit
  from stock (a sales issue at cost, so it lands in cost of goods sold).
- Every step adds an entry to the claim's service history and is audited.
"""

from __future__ import annotations

import calendar
import datetime
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import APIException, PermissionDenied

from apps.access.services import has_permission
from apps.audit.services import record_event
from apps.catalog.models import Category, ProductVariant, Tracking
from apps.inventory.models import Bucket, MovementType, SerialNumber, SerialStatus, StockBalance
from apps.inventory.services import DocumentRef, MovementLine, StockError, post_movements
from apps.organizations.models import Warehouse
from apps.organizations.numbering import next_number

from .models import (
    ClaimStatus,
    ServiceEntry,
    SourceType,
    WarrantyAssignment,
    WarrantyClaim,
    WarrantyPolicy,
)

ZERO = Decimal(0)
OPEN_CLAIMS = [s for s in ClaimStatus.values if s != ClaimStatus.REJECTED]


class WarrantyError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "warranty_error"

    def __init__(self, detail: str, code: str | None = None) -> None:
        super().__init__(detail, code or self.default_code)


class WarrantyConflict(WarrantyError):
    status_code = status.HTTP_409_CONFLICT  # type: ignore[assignment]
    default_code = "warranty_conflict"


def _require(user: Any, code: str, **target: Any) -> None:
    if not has_permission(user, code, **target):
        raise PermissionDenied("You do not have permission for this branch or warehouse.")


def add_months(day: datetime.date, months: int) -> datetime.date:
    month = day.month - 1 + months
    year, month = day.year + month // 12, month % 12 + 1
    return day.replace(
        year=year, month=month, day=min(day.day, calendar.monthrange(year, month)[1])
    )


# --- Policies and coverage ------------------------------------------------------


def create_policy(
    organization_id: Any, *, user: Any, code: str, name: str, duration_months: int, terms: str,
    request: Any = None,
) -> WarrantyPolicy:  # fmt: skip
    _require(user, "warranty.policy")
    if WarrantyPolicy.objects.filter(organization_id=organization_id, code__iexact=code).exists():
        raise WarrantyConflict("A policy with this code already exists.", "duplicate_code")
    policy = WarrantyPolicy.objects.create(
        organization_id=organization_id, code=code.strip().upper(), name=name.strip(),
        duration_months=duration_months, terms=terms.strip(), created_by=user,
    )  # fmt: skip
    record_event("warranty_policy.created", actor=user, organization_id=organization_id,
                 entity=policy, request=request,
                 metadata={"code": policy.code, "months": duration_months})  # fmt: skip
    return policy


def assign(
    organization_id: Any, *, user: Any, policy: WarrantyPolicy | None, product: Any = None,
    category: Any = None, request: Any = None,
) -> WarrantyAssignment:  # fmt: skip
    """From now on, ``policy`` covers the product or category (``None``: no warranty).
    Sales made before keep the policy that covered them."""
    _require(user, "warranty.policy")
    if (product is None) == (category is None):
        raise WarrantyError("Choose a product or a category.", "invalid_target")
    if policy is not None and not policy.is_active:
        raise WarrantyConflict("This policy is archived.", "policy_archived")
    now = timezone.now()
    with transaction.atomic():
        target = {"product": product} if product is not None else {"category": category}
        current = (
            WarrantyAssignment.objects.select_for_update()
            .filter(organization_id=organization_id, valid_to__isnull=True, **target)
            .first()
        )
        if current is not None:
            if current.policy_id == (policy.pk if policy else None):
                return current
            current.valid_to = now
            current.save(update_fields=["valid_to", "updated_at"])
        row = WarrantyAssignment.objects.create(
            organization_id=organization_id, policy=policy, valid_from=now, created_by=user,
            **target,
        )  # fmt: skip
        record_event("warranty.assigned", actor=user, organization_id=organization_id,
                     entity=row, request=request,
                     metadata={"policy": policy.code if policy else None,
                               "product": str(product.pk) if product else None,
                               "category": str(category.pk) if category else None})  # fmt: skip
    return row


def _covering(qs: Any, at: datetime.datetime) -> WarrantyAssignment | None:
    return (
        qs.filter(valid_from__lte=at)
        .filter(Q(valid_to__isnull=True) | Q(valid_to__gt=at))
        .select_related("policy")
        .order_by("-valid_from")
        .first()
    )


def policy_at(variant: ProductVariant, at: datetime.datetime) -> WarrantyPolicy | None:
    """The policy that covered the variant's product at ``at``: the product's own
    assignment, else its category's, else the nearest parent category's."""
    product = variant.product
    found = _covering(WarrantyAssignment.objects.filter(product=product), at)
    if found is not None:
        return found.policy
    category: Category | None = product.category
    seen: set[Any] = set()
    while category is not None and category.pk not in seen:
        seen.add(category.pk)
        found = _covering(WarrantyAssignment.objects.filter(category=category), at)
        if found is not None:
            return found.policy
        category = category.parent
    return None


# --- The original sale -----------------------------------------------------------


@dataclass
class Source:
    type: str
    line: Any
    number: str
    branch: Any
    variant: ProductVariant
    sold_at: datetime.datetime
    kept: Decimal  # base units sold and not returned or credited
    serials: list[str] = field(default_factory=list)
    customer_name: str = ""
    customer_phone: str = ""
    description: str = ""
    unit_code: str = ""


def _claimed(source: Source, exclude: Any = None) -> Decimal:
    key = {"till": "sale_line", "online": "online_line", "invoice": "invoice_line"}[source.type]
    return (
        WarrantyClaim.objects.filter(**{key: source.line}, status__in=OPEN_CLAIMS)
        .exclude(pk=exclude)
        .aggregate(t=Sum("quantity"))["t"]
        or ZERO
    )


def find_sources(organization_id: Any, user: Any, number: str) -> list[Source]:
    """Lines of the till sale, online order or invoice with this number that the user
    may claim on (``warranty.view`` in its branch)."""
    from apps.orders.models import SalesInvoice
    from apps.returns.models import ReturnRequestLine, ReturnStatus
    from apps.returns.services import handed_over_on
    from apps.sales.models import Sale, SaleStatus
    from apps.shop.models import OnlineOrder

    number = number.strip()
    out: list[Source] = []
    sale = (
        Sale.objects.filter(
            organization_id=organization_id, number__iexact=number, status=SaleStatus.COMPLETED
        )  # fmt: skip
        .select_related("branch", "customer")
        .first()
    )
    if (
        sale is not None
        and sale.completed_at
        and has_permission(user, "warranty.view", branch=sale.branch)
    ):
        for ln in sale.lines.select_related("variant__product__category", "unit"):
            out.append(Source(
                SourceType.TILL, ln, sale.number, sale.branch, ln.variant, sale.completed_at,
                ln.base_quantity - ln.returned_quantity * ln.factor, list(ln.serials or []),
                sale.customer.name if sale.customer else sale.customer_name,
                sale.customer_phone, ln.variant.display_name, ln.unit.code,
            ))  # fmt: skip
        return out
    order = (
        OnlineOrder.objects.filter(organization_id=organization_id, number__iexact=number)
        .select_related("branch")
        .first()
    )
    if order is not None and has_permission(user, "warranty.view", branch=order.branch):
        handed = handed_over_on(order)
        if handed is None:
            return []
        sold_at = order.fulfilled_at or timezone.make_aware(
            datetime.datetime.combine(handed, datetime.time(12))
        )
        for oln in order.lines.select_related("variant__product__category", "unit"):
            returned = (
                ReturnRequestLine.objects.filter(
                    order_line=oln,
                    request__status__in=[ReturnStatus.RECEIVED, ReturnStatus.REFUNDED],
                ).aggregate(t=Sum("base_quantity"))["t"]
                or ZERO
            )
            out.append(Source(
                SourceType.ONLINE, ln, order.number, order.branch, oln.variant, sold_at,
                oln.delivered_quantity - returned, [], order.contact_name, order.contact_phone,
                oln.variant.display_name, oln.unit.code,
            ))  # fmt: skip
        return out
    invoice = (
        SalesInvoice.objects.filter(organization_id=organization_id, number__iexact=number)
        .select_related("branch", "customer")
        .first()
    )
    if invoice is not None and has_permission(user, "warranty.view", branch=invoice.branch):
        sold_at = timezone.make_aware(datetime.datetime.combine(invoice.date, datetime.time(12)))
        for iln in invoice.lines.select_related(
            "order_line__variant__product__category", "order_line__unit"
        ):
            ol = iln.order_line
            out.append(Source(
                SourceType.INVOICE, iln, invoice.number, invoice.branch, ol.variant, sold_at,
                iln.base_quantity - iln.credited_quantity * ol.factor, [], invoice.customer.name,
                invoice.customer.phone,
                ol.variant.display_name, ol.unit.code,
            ))  # fmt: skip
    return out


def coverage(source: Source, today: datetime.date | None = None) -> dict[str, Any]:
    """What the warranty looks like for one sold line: policy, dates, what is left."""
    policy = policy_at(source.variant, source.sold_at)
    purchased = timezone.localdate(source.sold_at)
    ends = add_months(purchased, policy.duration_months) if policy else None
    today = today or timezone.localdate()
    claimable = source.kept - _claimed(source)
    return {
        "policy": policy,
        "purchased_on": purchased,
        "warranty_ends_on": ends,
        "covered": bool(policy and ends and today <= ends),
        "claimable": max(claimable, ZERO),
    }


# --- Claims ------------------------------------------------------------------------


def _history(claim: WarrantyClaim, action: str, user: Any, note: str = "") -> None:
    ServiceEntry.objects.create(claim=claim, action=action, status=claim.status, note=note,
                                recorded_by=user)  # fmt: skip


def _audit(action: str, claim: WarrantyClaim, user: Any, request: Any, **meta: Any) -> None:
    record_event(
        action, actor=user, organization_id=claim.organization_id, branch_id=claim.branch_id,
        entity=claim, request=request, metadata={"number": claim.number, **meta},
    )  # fmt: skip


def create_claim(
    source: Source, *, user: Any, quantity: Decimal, problem: str, serial: str = "",
    customer_name: str = "", customer_phone: str = "", request: Any = None,
) -> WarrantyClaim:  # fmt: skip
    _require(user, "warranty.claim", branch=source.branch)
    if not problem.strip():
        raise WarrantyError("Describe the problem.", "problem_required")
    if quantity <= 0:
        raise WarrantyError("Quantities must be more than zero.", "invalid_quantity")
    variant = source.variant
    serial_row: SerialNumber | None = None
    serial = serial.strip().upper()
    if variant.product.tracking == Tracking.SERIAL:
        if not serial:
            raise WarrantyError(f"{variant.sku} needs its serial number.", "serial_required")
        if quantity != 1:
            raise WarrantyError("Claim serial-numbered items one at a time.", "invalid_quantity")
        if source.serials and serial not in [s.upper() for s in source.serials]:
            raise WarrantyConflict("That serial number was not sold on this line.",
                                   "serial_not_sold")  # fmt: skip
        serial_row = SerialNumber.objects.filter(variant=variant, serial__iexact=serial).first()
        if serial_row is None or serial_row.status != SerialStatus.ISSUED:
            raise WarrantyConflict("That serial number is not with a customer.", "serial_not_sold")
        if WarrantyClaim.objects.filter(
            serial=serial_row, status__in=[s for s in OPEN_CLAIMS if s != ClaimStatus.COMPLETED]
        ).exists():
            raise WarrantyConflict("This serial number already has an open claim.",
                                   "already_claimed")  # fmt: skip
    with transaction.atomic():
        # Serialise claims on the same line.
        type(source.line).objects.select_for_update().get(pk=source.line.pk)
        info = coverage(source)
        policy: WarrantyPolicy | None = info["policy"]
        if policy is None:
            raise WarrantyConflict(f"{variant.sku} was sold without a warranty.", "no_warranty")
        if not info["covered"]:
            raise WarrantyConflict(
                f"The warranty ended on {info['warranty_ends_on'].isoformat()}.", "out_of_warranty"
            )
        if quantity > info["claimable"]:
            raise WarrantyConflict(
                f"Only {info['claimable'].normalize():f} of {variant.sku} can be claimed.",
                "over_claimed",
            )
        key = {"till": "sale_line", "online": "online_line", "invoice": "invoice_line"}[source.type]
        claim = WarrantyClaim.objects.create(
            organization_id=source.branch.organization_id,
            number=next_number(source.branch.organization_id, "WC-"),
            branch=source.branch, status=ClaimStatus.RECEIVED, source_type=source.type,
            **{key: source.line}, source_number=source.number, variant=variant,
            serial=serial_row, quantity=quantity,
            customer_name=(customer_name or source.customer_name or "—")[:200],
            customer_phone=(customer_phone or source.customer_phone)[:30],
            problem=problem.strip(), purchased_on=info["purchased_on"],
            warranty_ends_on=info["warranty_ends_on"], policy=policy,
            policy_snapshot={"code": policy.code, "name": policy.name,
                             "duration_months": policy.duration_months, "terms": policy.terms},
            created_by=user,
        )  # fmt: skip
        _history(claim, "received", user, problem.strip())
        _audit("warranty_claim.created", claim, user, request, source=source.number,
               sku=variant.sku, serial=serial)  # fmt: skip
    return claim


def _lock(claim: WarrantyClaim) -> WarrantyClaim:
    return (
        WarrantyClaim.objects.select_for_update(of=("self",))
        .select_related("branch", "variant__product")
        .get(pk=claim.pk)
    )


def inspect(claim: WarrantyClaim, *, user: Any, note: str, request: Any = None) -> WarrantyClaim:
    _require(user, "warranty.claim", branch=claim.branch)
    if not note.strip():
        raise WarrantyError("Write what the inspection found.", "note_required")
    with transaction.atomic():
        claim = _lock(claim)
        if claim.status != ClaimStatus.RECEIVED:
            raise WarrantyConflict("This claim was already inspected.", "invalid_state")
        claim.status, claim.inspection_note = ClaimStatus.INSPECTED, note.strip()
        claim.save(update_fields=["status", "inspection_note", "updated_at"])
        _history(claim, "inspected", user, note.strip())
        _audit("warranty_claim.inspected", claim, user, request)
    return claim


DECISIONS = {"repair": ClaimStatus.REPAIR, "replace": ClaimStatus.REPLACE,
             "reject": ClaimStatus.REJECTED}  # fmt: skip


def decide(
    claim: WarrantyClaim, *, user: Any, decision: str, reason: str = "", request: Any = None
) -> WarrantyClaim:
    _require(user, "warranty.approve", branch=claim.branch)
    if decision not in DECISIONS:
        raise WarrantyError("Choose repair, replace or reject.", "invalid_decision")
    if decision == "reject" and not reason.strip():
        raise WarrantyError("Say why the claim is rejected.", "reason_required")
    with transaction.atomic():
        claim = _lock(claim)
        if claim.status != ClaimStatus.INSPECTED:
            raise WarrantyConflict("Inspect the item before deciding.", "invalid_state")
        claim.status = DECISIONS[decision]
        claim.decision_reason = reason.strip()[:300]
        claim.decided_by, claim.decided_at = user, timezone.now()
        claim.save(update_fields=["status", "decision_reason", "decided_by", "decided_at",
                                  "updated_at"])  # fmt: skip
        _history(claim, decision, user, claim.decision_reason)
        _audit(f"warranty_claim.{decision}", claim, user, request, reason=claim.decision_reason)
    return claim


def _replacement_lines(
    claim: WarrantyClaim, warehouse: Warehouse, serial: str
) -> list[MovementLine]:
    variant, base = claim.variant, claim.quantity
    if variant.product.tracking == Tracking.SERIAL:
        row = SerialNumber.objects.filter(
            variant=variant, serial__iexact=serial.strip(), status=SerialStatus.IN_STOCK,
            location__warehouse=warehouse,
        ).select_related("location").first()  # fmt: skip
        if row is None or not serial.strip():
            raise WarrantyConflict("Scan a serial number in stock at that warehouse.",
                                   "serial_not_in_stock")  # fmt: skip
        assert row.location is not None  # in stock means it has a location
        return [MovementLine(row.location, variant, -base, MovementType.SALES_ISSUE,
                             Bucket.ON_HAND, None, serials=[row.serial],
                             note=claim.number)]  # fmt: skip
    lines: list[MovementLine] = []
    remaining = base
    balances = (
        StockBalance.objects.select_for_update()
        .filter(variant=variant, warehouse=warehouse, on_hand__gt=0)
        .select_related("location", "lot")
        .order_by("lot__expiry_date", "location__code")
    )
    for b in balances:
        free = b.on_hand - b.reserved
        take = min(free, remaining)
        if take <= 0:
            continue
        lines.append(MovementLine(b.location, variant, -take, MovementType.SALES_ISSUE,
                                  Bucket.ON_HAND, b.lot, note=claim.number))  # fmt: skip
        remaining -= take
        if remaining <= 0:
            break
    if remaining > 0:
        raise WarrantyConflict(f"Not enough {variant.sku} in stock at {warehouse.code}.",
                               "insufficient_stock")  # fmt: skip
    return lines


def complete(
    claim: WarrantyClaim, *, user: Any, note: str = "", warehouse: Warehouse | None = None,
    serial: str = "", request: Any = None,
) -> WarrantyClaim:  # fmt: skip
    """Repaired and returned, replaced from stock, or a rejected item handed back."""
    _require(user, "warranty.claim", branch=claim.branch)
    with transaction.atomic():
        claim = _lock(claim)
        if claim.status not in (ClaimStatus.REPAIR, ClaimStatus.REPLACE, ClaimStatus.REJECTED):
            raise WarrantyConflict("Decide the claim before completing it.", "invalid_state")
        if claim.status == ClaimStatus.REPLACE:
            if warehouse is None:
                raise WarrantyError("Choose the warehouse the replacement comes from.",
                                    "warehouse_required")  # fmt: skip
            _require(user, "inventory.view", warehouse=warehouse)
            try:
                post_movements(_replacement_lines(claim, warehouse, serial), user=user,
                               document=DocumentRef("warranty_claim", str(claim.pk),
                                                    claim.number))  # fmt: skip
            except StockError as exc:
                raise WarrantyConflict(str(exc.detail), "insufficient_stock") from exc
            claim.replacement_warehouse = warehouse
            claim.replacement_serial = serial.strip().upper()
        decided = claim.status
        claim.status, claim.completed_at = ClaimStatus.COMPLETED, timezone.now()
        claim.save(update_fields=["status", "completed_at", "replacement_warehouse",
                                  "replacement_serial", "updated_at"])  # fmt: skip
        _history(claim, "completed", user, note.strip())
        _audit("warranty_claim.completed", claim, user, request, decision=decided,
               warehouse=warehouse.code if warehouse else None)  # fmt: skip
    return claim


def add_note(claim: WarrantyClaim, *, user: Any, note: str) -> WarrantyClaim:
    _require(user, "warranty.claim", branch=claim.branch)
    if not note.strip():
        raise WarrantyError("Write a note.", "note_required")
    _history(claim, "note", user, note.strip())
    return claim
