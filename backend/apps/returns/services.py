"""Return authorisations for online orders: request, authorise, receive, inspect, refund.

Rules (spec 7.12 and the Phase 9 acceptance criteria):

- Only goods handed over can be asked back, never more than was handed over less
  what other open requests already ask for, and only within the policy's window
  (snapshotted on the request). "No longer needed" can be switched off by policy.
- A request is authorised or rejected by someone with ``sales.refund`` in the branch.
- Received goods go into quarantine at the cost they left with: not sellable until
  someone with ``inventory.approve`` in the warehouse restocks them or marks them
  damaged.
- The refund is the value of the goods received, never more than is left of the
  order's payment; it goes back through the payment provider. The sales return is
  posted (sales returns against the customer's receivable) before the refund leaves.
"""

from __future__ import annotations

import datetime
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from django.db import transaction
from django.db.models import Max, Sum
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import APIException, PermissionDenied

from apps.access.services import has_permission
from apps.accounting.models import EventKind
from apps.accounting.outbox import enqueue
from apps.audit.services import record_event
from apps.core.decimals import q_money, q_price, q_quantity
from apps.inventory.models import Bucket, MovementType, StockMovement
from apps.inventory.services import (
    DocumentRef,
    MovementLine,
    StockError,
    move_between_buckets,
    post_movements,
)
from apps.organizations.models import StockLocation
from apps.organizations.numbering import next_number
from apps.sales.models import Disposition
from apps.shop import services as shop
from apps.shop.models import FulfilmentStatus, OnlineOrder, OnlineOrderLine, OrderPaymentStatus

from .models import (
    OPEN_STATUSES,
    ReturnPolicy,
    ReturnReason,
    ReturnRequest,
    ReturnRequestLine,
    ReturnStatus,
)

ZERO = Decimal(0)


class ReturnError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "return_error"

    def __init__(self, detail: str, code: str | None = None) -> None:
        super().__init__(detail, code or self.default_code)


class ReturnConflict(ReturnError):
    status_code = status.HTTP_409_CONFLICT  # type: ignore[assignment]
    default_code = "return_conflict"


def policy_for(organization_id: Any) -> ReturnPolicy:
    policy, _ = ReturnPolicy.objects.get_or_create(organization_id=organization_id)
    return policy


def _require(user: Any, code: str, **target: Any) -> None:
    if not has_permission(user, code, **target):
        raise PermissionDenied("You do not have permission for this branch or warehouse.")


def _audit(action: str, rma: ReturnRequest, user: Any, request: Any, **meta: Any) -> None:
    record_event(
        action, actor=user, organization_id=rma.organization_id, branch_id=rma.branch_id,
        entity=rma, request=request,
        metadata={"number": rma.number, "order": rma.order.number, **meta},
    )  # fmt: skip


def handed_over_on(order: OnlineOrder) -> datetime.date | None:
    """The day the last goods reached the customer (pickup or delivery)."""
    when = order.fulfilled_at or order.deliveries.aggregate(last=Max("delivered_at"))["last"]
    return timezone.localdate(when) if when else None


def returnable_quantity(line: OnlineOrderLine, *, exclude: Any = None) -> Decimal:
    """Handed over, less what open requests already ask back (in the line's unit)."""
    asked = (
        ReturnRequestLine.objects.filter(order_line=line, request__status__in=OPEN_STATUSES)
        .exclude(request_id=exclude)
        .aggregate(total=Sum("base_quantity"))["total"]
        or ZERO
    )
    return q_quantity((line.delivered_quantity - asked) / line.factor)


@dataclass
class LineRequest:
    order_line: OnlineOrderLine
    quantity: Decimal


def create_request(
    order: OnlineOrder,
    *,
    user: Any,
    reason: str,
    lines: list[LineRequest],
    note: str = "",
    request: Any = None,
) -> ReturnRequest:
    _require(user, "sales.create", branch=order.branch)
    if reason not in ReturnReason.values:
        raise ReturnError("Choose a reason for the return.", "invalid_reason")
    if not lines:
        raise ReturnError("Choose what the customer is returning.", "nothing_to_return")
    with transaction.atomic():
        order = shop.lock_order(order.pk)
        if order.payment_status not in (OrderPaymentStatus.PAID, OrderPaymentStatus.REFUND_PENDING):
            raise ReturnConflict("Only paid orders can be returned.", "not_paid")
        if order.fulfilment_status not in (
            FulfilmentStatus.FULFILLED,
            FulfilmentStatus.PARTIALLY_FULFILLED,
        ):
            raise ReturnConflict(
                "Nothing has been handed over yet; cancel the order instead.", "not_fulfilled"
            )
        policy = policy_for(order.organization_id)
        snapshot = {
            "window_days": policy.window_days,
            "allow_change_of_mind": policy.allow_change_of_mind,
        }
        if reason == ReturnReason.CHANGE_OF_MIND and not policy.allow_change_of_mind:
            raise ReturnConflict(
                "Returns of goods no longer needed are not accepted.", "not_eligible"
            )
        handed = handed_over_on(order)
        today = timezone.localdate()
        if handed is None or (today - handed).days > policy.window_days:
            raise ReturnConflict(
                f"Returns are accepted within {policy.window_days} days of delivery.",
                "return_window_passed",
            )
        rows: list[ReturnRequestLine] = []
        seen: set[Any] = set()
        for item in lines:
            line = item.order_line
            if line.order_id != order.pk or line.pk in seen:
                raise ReturnError("That line is not on this order.", "invalid_line")
            seen.add(line.pk)
            if item.quantity <= 0:
                raise ReturnError("Quantities must be more than zero.", "invalid_quantity")
            left = returnable_quantity(line)
            if item.quantity > left:
                raise ReturnConflict(
                    f"Only {left.normalize():f} of {line.variant.sku} can be returned.",
                    "over_returned",
                )
            base = q_quantity(item.quantity * line.factor)
            if item.quantity == left:
                # The last of the line takes exactly what is left of its value.
                taken = (
                    ReturnRequestLine.objects.filter(
                        order_line=line, request__status__in=OPEN_STATUSES
                    ).aggregate(total=Sum("amount"))["total"]
                    or ZERO
                )
                delivered_value = q_money(
                    line.line_total * line.delivered_quantity / line.base_quantity
                )
                amount = delivered_value - taken
            else:
                amount = q_money(line.unit_price * item.quantity)
            rows.append(ReturnRequestLine(
                order_line=line, quantity=item.quantity, base_quantity=base, amount=amount,
            ))  # fmt: skip
        total = sum((r.amount for r in rows), ZERO)
        if total <= 0:
            raise ReturnError("A return must be worth more than zero.", "zero_return")
        rma = ReturnRequest.objects.create(
            organization_id=order.organization_id,
            number=next_number(order.organization_id, "RMA-"),
            order=order, branch=order.branch, warehouse=order.warehouse,
            status=ReturnStatus.REQUESTED, reason=reason, note=note[:300], total=total,
            policy_snapshot=snapshot, requested_by=user,
        )  # fmt: skip
        for r in rows:
            r.request = rma
        ReturnRequestLine.objects.bulk_create(rows)
        _audit("return_request.created", rma, user, request, total=str(total), reason=reason)
    return rma


def _ref(rma: ReturnRequest) -> DocumentRef:
    return DocumentRef("return_request", str(rma.pk), rma.number)


def _lock(rma: ReturnRequest) -> ReturnRequest:
    return (
        ReturnRequest.objects.select_for_update(of=("self",))
        .select_related("order", "branch", "warehouse")
        .get(pk=rma.pk)
    )


def decide(
    rma: ReturnRequest, *, user: Any, approve: bool, note: str = "", request: Any = None
) -> ReturnRequest:
    _require(user, "sales.refund", branch=rma.branch)
    if not approve and not note.strip():
        raise ReturnError("Say why the return is rejected.", "reason_required")
    with transaction.atomic():
        rma = _lock(rma)
        if rma.status != ReturnStatus.REQUESTED:
            raise ReturnConflict("This return was already decided.", "invalid_state")
        rma.status = ReturnStatus.AUTHORISED if approve else ReturnStatus.REJECTED
        rma.decided_by, rma.decided_at, rma.decision_note = user, timezone.now(), note.strip()[:300]
        rma.save(
            update_fields=["status", "decided_by", "decided_at", "decision_note", "updated_at"]
        )
        _audit("return_request.authorised" if approve else "return_request.rejected",
               rma, user, request, note=rma.decision_note)  # fmt: skip
    return rma


def cancel(rma: ReturnRequest, *, user: Any, note: str, request: Any = None) -> ReturnRequest:
    _require(user, "sales.create", branch=rma.branch)
    if not note.strip():
        raise ReturnError("Say why the return is cancelled.", "reason_required")
    with transaction.atomic():
        rma = _lock(rma)
        if rma.status not in (ReturnStatus.REQUESTED, ReturnStatus.AUTHORISED):
            raise ReturnConflict("Goods already received cannot be cancelled.", "invalid_state")
        rma.status = ReturnStatus.CANCELLED
        rma.decision_note = note.strip()[:300]
        rma.save(update_fields=["status", "decision_note", "updated_at"])
        _audit("return_request.cancelled", rma, user, request, note=rma.decision_note)
    return rma


def _issues(order: OnlineOrder, line: OnlineOrderLine) -> list[StockMovement]:
    """The movements that issued this line's goods, newest first."""
    documents = [str(order.pk), *(str(d) for d in order.deliveries.values_list("pk", flat=True))]
    return list(
        StockMovement.objects.filter(
            document_type__in=["online_order", "delivery"], document_id__in=documents,
            variant=line.variant, movement_type=MovementType.SALES_ISSUE,
        ).order_by("-id")
    )  # fmt: skip


def _taken_back(line: OnlineOrderLine) -> Decimal:
    return sum(
        (
            Decimal(p["quantity"])
            for r in ReturnRequestLine.objects.filter(order_line=line).exclude(allocations=[])
            for p in r.allocations
        ),
        ZERO,
    )


def receive(rma: ReturnRequest, *, user: Any, request: Any = None) -> ReturnRequest:
    """The goods are back: into quarantine at the cost they left with."""
    _require(user, "inventory.receive", warehouse=rma.warehouse)
    with transaction.atomic():
        rma = _lock(rma)
        if rma.status != ReturnStatus.AUTHORISED:
            raise ReturnConflict("Only authorised returns can be received.", "invalid_state")
        moves: list[MovementLine] = []
        lines = list(rma.lines.select_for_update().select_related("order_line__variant"))
        for row in lines:
            line = row.order_line
            already = _taken_back(line)
            remaining = row.base_quantity
            placed: list[dict[str, Any]] = []
            for issue in _issues(rma.order, line):
                if remaining <= 0:
                    break
                issued = -issue.quantity
                used = min(already, issued)
                already -= used
                take = min(issued - used, remaining)
                if take <= 0:
                    continue
                unit_cost = -issue.value / issued
                moves.append(MovementLine(
                    StockLocation.objects.get(pk=issue.location_id), line.variant, take,
                    MovementType.CUSTOMER_RETURN, Bucket.QUARANTINE, issue.lot,
                    value=q_price(unit_cost * take), note=rma.number,
                ))  # fmt: skip
                placed.append({"location": str(issue.location_id),
                               "lot": str(issue.lot_id) if issue.lot_id else None,
                               "quantity": str(take)})  # fmt: skip
                remaining -= take
            if remaining > 0:
                raise ReturnError(
                    "Could not match the returned goods to what was issued.", "invalid_line"
                )
            row.allocations = placed
            row.disposition = Disposition.PENDING
        ReturnRequestLine.objects.bulk_update(lines, ["allocations", "disposition", "updated_at"])
        try:
            post_movements(moves, user=user, document=_ref(rma))
        except StockError as exc:
            raise ReturnError(str(exc.detail), "stock_error") from exc
        rma.status = ReturnStatus.RECEIVED
        rma.received_by, rma.received_at = user, timezone.now()
        rma.save(update_fields=["status", "received_by", "received_at", "updated_at"])
        _audit("return_request.received", rma, user, request)
    return rma


def inspect(
    rma: ReturnRequest, *, line_id: Any, user: Any, disposition: str, request: Any = None
) -> ReturnRequest:
    """Restock the line's goods or mark them damaged; until then they are not sellable."""
    _require(user, "inventory.approve", warehouse=rma.warehouse)
    if disposition not in (Disposition.RESTOCKED, Disposition.DAMAGED):
        raise ReturnError("Choose restock or damaged.", "invalid_disposition")
    with transaction.atomic():
        rma = _lock(rma)
        row = (
            rma.lines.select_for_update(of=("self",))
            .select_related("order_line__variant")
            .filter(pk=line_id)
            .first()
        )
        if row is None:
            raise ReturnError("That line is not on this return.", "invalid_line")
        if row.disposition != Disposition.PENDING:
            raise ReturnConflict("This line is not waiting for inspection.", "already_inspected")
        restock = disposition == Disposition.RESTOCKED
        variant = row.order_line.variant
        moves: list[MovementLine] = []
        for pick in row.allocations:
            pair = move_between_buckets(
                location=StockLocation.objects.get(pk=pick["location"]), variant=variant,
                quantity=Decimal(pick["quantity"]), from_bucket=Bucket.QUARANTINE,
                to_bucket=Bucket.ON_HAND if restock else Bucket.DAMAGED,
                movement_type=MovementType.RELEASE if restock else MovementType.DAMAGE,
                lot=variant.lots.get(pk=pick["lot"]) if pick.get("lot") else None,
                note=rma.number,
            )  # fmt: skip
            pair[1].mirror_of = len(moves)
            moves.extend(pair)
        try:
            post_movements(moves, user=user, document=_ref(rma))
        except StockError as exc:
            raise ReturnError(str(exc.detail), "stock_error") from exc
        row.disposition = disposition
        row.disposition_by, row.disposition_at = user, timezone.now()
        row.save(update_fields=["disposition", "disposition_by", "disposition_at", "updated_at"])
        _audit("return_request.inspected", rma, user, request, line=str(row.pk),
               sku=variant.sku, disposition=disposition)  # fmt: skip
    return rma


def refund(rma: ReturnRequest, *, user: Any, request: Any = None) -> ReturnRequest:
    """Pay back the value of the goods received, through the payment provider. If the
    provider refused, calling it again tries the payment refund again."""
    from apps.payments.models import PaymentRefund, RefundStatus
    from apps.payments.services import request_refund

    _require(user, "sales.refund", branch=rma.branch)
    with transaction.atomic():
        rma = _lock(rma)
        retry = rma.status == ReturnStatus.REFUNDED and (
            rma.refund is None or rma.refund.status == RefundStatus.FAILED
        )
        if not retry:
            if rma.status != ReturnStatus.RECEIVED:
                raise ReturnConflict("Refund once the goods are received.", "invalid_state")
            if rma.lines.filter(disposition=Disposition.PENDING).exists():
                raise ReturnConflict(
                    "Inspect every returned line before refunding.", "inspection_pending"
                )
            order = shop.lock_order(rma.order_id)
            if rma.total > order.paid_total - order.refunded_total:
                raise ReturnConflict(
                    "That is more than is left to refund on this order.", "over_refund"
                )
            # The sale is reversed in the books whatever the provider answers.
            rma.status = ReturnStatus.REFUNDED
            rma.refunded_by, rma.refunded_at = user, timezone.now()
            rma.save(update_fields=["status", "refunded_by", "refunded_at", "updated_at"])
            enqueue(rma.organization_id, EventKind.ONLINE_RETURN, rma.pk, number=rma.number)
        _audit("return_request.refund_retried" if retry else "return_request.refunded",
               rma, user, request, total=str(rma.total))  # fmt: skip
        attempt = (
            1
            + PaymentRefund.objects.filter(
                order_id=rma.order_id, idempotency_key__startswith=f"return-{rma.pk}-"
            ).count()
        )
    # Outside the transaction, as for any online refund: the provider may call back first.
    payment_refund = request_refund(
        order=rma.order, user=user, reason=f"Return {rma.number}",
        idempotency_key=f"return-{rma.pk}-{attempt}", request=request,
        returned_amount=rma.total,
    )  # fmt: skip
    ReturnRequest.objects.filter(pk=rma.pk).update(refund=payment_refund)
    rma.refresh_from_db()
    return rma
