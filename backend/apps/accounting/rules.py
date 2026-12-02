"""Posting rules: which accounts each business event debits and credits.

Each rule reads the source documents and returns a :class:`Plan` (date, memo and
balanced lines) or ``None`` when the event has no financial effect. The accounts
come from the effective ``AccountMapping`` on the journal's date. The policy each
rule implements is described in docs/accounting/ACCOUNTING_POLICY.md and must be
approved by the business's accountant before production use.
"""

from __future__ import annotations

import datetime
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from apps.core.decimals import q_money

from .models import EventKind, JournalEntry, MappingKey, PostingEvent
from .posting import ZERO, AccountingError, Line, Mapper, flip, lines_of, local_date, merge, signed

K = MappingKey


@dataclass
class Plan:
    date: datetime.date
    memo: str
    lines: list[Line] = field(default_factory=list)
    reversal_of: JournalEntry | None = None


Rule = Callable[[PostingEvent, Mapper], Plan | None]
RULES: dict[str, Rule] = {}


def rule(kind: str) -> Callable[[Rule], Rule]:
    def register(fn: Rule) -> Rule:
        RULES[kind] = fn
        return fn

    return register


def build(event: PostingEvent) -> Plan | None:
    fn = RULES.get(event.kind)
    if fn is None:
        raise AccountingError(f"No posting rule for “{event.kind}”.", "no_rule")
    date = event.post_on or local_date(event.occurred_at)
    plan = fn(event, Mapper(event.organization_id, date))
    if plan is None:
        return None
    plan.lines = merge(plan.lines)
    if not plan.lines:
        return None
    return plan


def _date(event: PostingEvent) -> datetime.date:
    return local_date(event.occurred_at)


# --- Stock -------------------------------------------------------------------------

# The account on the other side of the inventory change, by movement type.
STOCK_COUNTER = {
    "opening": K.OPENING_EQUITY,
    "purchase_receipt": K.GRNI,
    "supplier_return": K.ACCOUNTS_PAYABLE,
    "transfer_out": K.GOODS_IN_TRANSIT,
    "transfer_in": K.GOODS_IN_TRANSIT,
    "adjustment_in": K.INVENTORY_ADJUSTMENT,
    "adjustment_out": K.INVENTORY_ADJUSTMENT,
    "stocktake_gain": K.INVENTORY_ADJUSTMENT,
    "stocktake_loss": K.INVENTORY_ADJUSTMENT,
    "write_off": K.INVENTORY_WRITE_OFF,
    "sales_issue": K.COGS,
    "customer_return": K.COGS,
    # Moves between buckets of the same stock: value stays in inventory.
    "damage": K.INVENTORY,
    "quarantine": K.INVENTORY,
    "release": K.INVENTORY,
}


@rule(EventKind.STOCK)
def stock(event: PostingEvent, account: Mapper) -> Plan | None:
    """Inventory changes by the movements' value; the counter account depends on why."""
    from apps.inventory.models import StockMovement

    movements = list(
        StockMovement.objects.filter(
            id__in=event.payload.get("movement_ids", []), organization_id=event.organization_id
        ).select_related("warehouse", "reversal_of")
    )
    valued = [m for m in movements if m.value]
    if not valued:
        return None
    inventory = account(K.INVENTORY)
    lines: list[Line] = []
    receipts: dict[str, Decimal] = {}
    for m in valued:
        kind = m.reversal_of.movement_type if m.reversal_of else m.movement_type
        if kind not in STOCK_COUNTER:
            raise AccountingError(f"No posting rule for stock movement “{kind}”.", "no_rule")
        branch = m.warehouse.branch_id
        lines.append(signed(inventory, m.value, branch_id=branch))
        counter_key = STOCK_COUNTER[kind]
        if kind == "purchase_receipt" and m.document_type == "goods_receipt":
            receipts[m.document_id] = receipts.get(m.document_id, ZERO) + m.value
            lines.append(signed(account(K.GRNI), -m.value, branch_id=branch))
        elif kind == "supplier_return":
            lines.append(_supplier_return_line(m, account))
        else:
            lines.append(signed(account(counter_key), -m.value, branch_id=branch))
    # Freight on a receipt is owed to whoever carried it, not to the supplier.
    if receipts:
        from apps.purchasing.models import GoodsReceipt

        for receipt in GoodsReceipt.objects.filter(pk__in=list(receipts)).select_related(
            "warehouse"
        ):
            if receipt.freight:
                branch = receipt.warehouse.branch_id
                lines.append(signed(account(K.GRNI), receipt.freight, branch_id=branch))
                lines.append(signed(account(K.ACCRUED_FREIGHT), -receipt.freight, branch_id=branch))
    first = valued[0]
    label = first.document_number or first.document_type or "stock"
    return Plan(_date(event), f"Stock: {first.get_movement_type_display()} {label}", lines)


def _supplier_return_line(movement: Any, account: Mapper) -> Line:
    """Goods sent back reduce what we owe the supplier: a debit note open item."""
    from apps.purchasing.models import SupplierReturn

    doc = (
        SupplierReturn.objects.filter(pk=movement.document_id).select_related("supplier").first()
        if movement.document_type == "supplier_return"
        else None
    )
    if doc is None:
        return signed(account(K.GRNI), -movement.value, branch_id=movement.warehouse.branch_id)
    return signed(
        account(K.ACCOUNTS_PAYABLE),
        -movement.value,
        supplier_id=doc.supplier_id,
        reference=doc.number,
        party_name=doc.supplier.name,
        description="Debit note: goods returned",
    )


# --- Point of sale -----------------------------------------------------------------

METHOD_KEY = {"cash": K.POS_CASH, "card": K.CARD_CLEARING, "bank_transfer": K.BANK}


def _till_line(sale: Any, method: str, amount: Decimal, account: Mapper) -> Line:
    """Money for cash, card and transfer; for ``on_account`` the customer's receivable,
    referenced by the sale number and due after the customer's terms."""
    if method == "on_account":
        return signed(
            account(K.ACCOUNTS_RECEIVABLE), amount, branch_id=sale.branch_id,
            customer_id=sale.customer_id, reference=sale.number,
            party_name=sale.customer_name, due_date=sale.due_date,
        )  # fmt: skip
    return signed(account(METHOD_KEY[method]), amount, branch_id=sale.branch_id)


@rule(EventKind.POS_SALE)
def pos_sale(event: PostingEvent, account: Mapper) -> Plan | None:
    from apps.sales.models import Sale

    sale = Sale.objects.get(pk=event.source_id)
    branch = sale.branch_id
    lines = [_till_line(sale, p.method, p.amount, account) for p in sale.payments.all()]
    lines.append(signed(account(K.SALES_REVENUE), -sale.subtotal, branch_id=branch))
    if sale.discount_total:
        lines.append(signed(account(K.SALES_DISCOUNTS), sale.discount_total, branch_id=branch))
    return Plan(_date(event), f"Sale {sale.number}", lines)


@rule(EventKind.SALE_RETURN)
def sale_return(event: PostingEvent, account: Mapper) -> Plan | None:
    from apps.sales.models import SaleReturn

    ret = SaleReturn.objects.select_related("sale").get(pk=event.source_id)
    if not ret.refund_total:
        return None
    branch = ret.branch_id
    lines = [
        signed(account(K.SALES_RETURNS), ret.refund_total, branch_id=branch),
        _till_line(ret.sale, ret.refund_method, -ret.refund_total, account),
    ]
    return Plan(_date(event), f"Return {ret.number} on {ret.sale.number}", lines)


@rule(EventKind.CASH_MOVEMENT)
def cash_movement(event: PostingEvent, account: Mapper) -> Plan | None:
    from apps.pos.models import CashMovement, CashMovementKind

    move = CashMovement.objects.select_related("session").get(pk=event.source_id)
    amount = move.amount if move.kind == CashMovementKind.PAID_IN else -move.amount
    branch = move.session.branch_id
    lines = [
        signed(account(K.POS_CASH), amount, branch_id=branch),
        signed(account(K.CASH_TRANSFER), -amount, branch_id=branch, description=move.reason),
    ]
    return Plan(_date(event), f"{move.get_kind_display()} {move.session.number}", lines)


@rule(EventKind.SESSION_CLOSE)
def session_close(event: PostingEvent, account: Mapper) -> Plan | None:
    from apps.pos.models import RegisterSession

    session = RegisterSession.objects.get(pk=event.source_id)
    difference = session.difference or ZERO
    if not difference:
        return None
    branch = session.branch_id
    lines = [
        signed(account(K.POS_CASH), difference, branch_id=branch),
        signed(account(K.CASH_OVER_SHORT), -difference, branch_id=branch),
    ]
    return Plan(_date(event), f"Till count difference {session.number}", lines)


# --- Online store ------------------------------------------------------------------


def _customer_dims(order: Any) -> dict[str, Any]:
    return {
        "branch_id": order.branch_id,
        "customer_id": order.customer_id,
        "reference": order.number,
        "party_name": order.contact_name,
    }


@rule(EventKind.ONLINE_PAYMENT)
def online_payment(event: PostingEvent, account: Mapper) -> Plan | None:
    """Money received at the provider is owed to the customer until goods are delivered."""
    from apps.payments.models import OnlinePayment

    payment = OnlinePayment.objects.select_related("order").get(pk=event.source_id)
    order = payment.order
    lines = [
        signed(account(K.GATEWAY_CLEARING), payment.amount, branch_id=order.branch_id),
        signed(account(K.ACCOUNTS_RECEIVABLE), -payment.amount, **_customer_dims(order)),
    ]
    return Plan(_date(event), f"Online payment for {order.number}", lines)


@rule(EventKind.ONLINE_REFUND)
def online_refund(event: PostingEvent, account: Mapper) -> Plan | None:
    from apps.payments.models import PaymentRefund

    refund = PaymentRefund.objects.select_related("order").get(pk=event.source_id)
    order = refund.order
    lines = [
        signed(account(K.ACCOUNTS_RECEIVABLE), refund.amount, **_customer_dims(order)),
        signed(account(K.GATEWAY_CLEARING), -refund.amount, branch_id=order.branch_id),
    ]
    return Plan(_date(event), f"Online refund for {order.number}", lines)


def _sale_lines(order: Any, account: Mapper, goods: Decimal, fee: Decimal) -> list[Line]:
    lines = [
        signed(account(K.ACCOUNTS_RECEIVABLE), goods + fee, **_customer_dims(order)),
        signed(account(K.SALES_REVENUE), -goods, branch_id=order.branch_id),
    ]
    if fee:
        # Delivery charges have their own account so they stay identifiable.
        lines.append(signed(account(K.DELIVERY_INCOME), -fee, branch_id=order.branch_id))
    return lines


@rule(EventKind.DELIVERY)
def delivery(event: PostingEvent, account: Mapper) -> Plan | None:
    """Revenue for what this delivery handed over; the delivery charge with the first."""
    from apps.delivery.models import Delivery
    from apps.shop.models import OnlineOrderLine

    record = Delivery.objects.select_related("order").get(pk=event.source_id)
    order = record.order
    order_lines = {str(ln.pk): ln for ln in OnlineOrderLine.objects.filter(order=order)}
    goods = ZERO
    for item in event.payload.get("lines", []):
        line = order_lines[item["order_line"]]
        before, after = Decimal(item["before"]), Decimal(item["after"])
        # Cumulative rounding: a line fully delivered recognises exactly its total.
        goods += q_money(line.line_total * after / line.base_quantity) - q_money(
            line.line_total * before / line.base_quantity
        )
    fee = Decimal(event.payload.get("fee", "0"))
    return Plan(
        _date(event),
        f"Delivery {record.number} for {order.number}",
        _sale_lines(order, account, goods, fee),
    )


@rule(EventKind.PICKUP)
def pickup(event: PostingEvent, account: Mapper) -> Plan | None:
    from apps.shop.models import OnlineOrder

    order = OnlineOrder.objects.get(pk=event.source_id)
    return Plan(
        _date(event),
        f"Collected order {order.number}",
        _sale_lines(order, account, order.subtotal, order.delivery_fee),
    )


@rule(EventKind.SALES_INVOICE)
def sales_invoice(event: PostingEvent, account: Mapper) -> Plan | None:
    """Goods sold on account: the customer owes the invoice total by its due date."""
    from apps.orders.models import SalesInvoice

    invoice = SalesInvoice.objects.select_related("customer").get(pk=event.source_id)
    branch = invoice.branch_id
    lines = [
        signed(
            account(K.ACCOUNTS_RECEIVABLE),
            invoice.total,
            branch_id=branch,
            customer_id=invoice.customer_id,
            reference=invoice.number,
            party_name=invoice.customer.name,
            due_date=invoice.due_date,
        ),
        signed(account(K.SALES_REVENUE), -invoice.subtotal, branch_id=branch),
    ]
    if invoice.discount_total:
        lines.append(signed(account(K.SALES_DISCOUNTS), invoice.discount_total, branch_id=branch))
    return Plan(invoice.date, f"Invoice {invoice.number} on account", lines)


@rule(EventKind.CREDIT_NOTE)
def credit_note(event: PostingEvent, account: Mapper) -> Plan | None:
    """The customer owes less on the credited invoice (same reference, so the open
    item shrinks). Goods put back on hand post separately as a stock movement."""
    from apps.orders.models import SalesCreditNote

    note = SalesCreditNote.objects.select_related("invoice", "customer").get(pk=event.source_id)
    branch = note.branch_id
    lines = [
        signed(account(K.SALES_RETURNS), note.total, branch_id=branch),
        signed(
            account(K.ACCOUNTS_RECEIVABLE),
            -note.total,
            branch_id=branch,
            customer_id=note.customer_id,
            reference=note.invoice.number,
            party_name=note.customer.name,
            due_date=note.invoice.due_date,
        ),  # fmt: skip
    ]
    return Plan(note.date, f"Credit note {note.number} on {note.invoice.number}", lines)


# --- Purchasing --------------------------------------------------------------------


@rule(EventKind.ONLINE_RETURN)
def online_return(event: PostingEvent, account: Mapper) -> Plan | None:
    """Goods taken back from an online order: the sale is reversed against what the
    customer is owed back; the refund then pays that out (``online_refund``)."""
    from apps.returns.models import ReturnRequest

    rma = ReturnRequest.objects.select_related("order").get(pk=event.source_id)
    order = rma.order
    lines = [
        signed(account(K.SALES_RETURNS), rma.total, branch_id=order.branch_id),
        signed(account(K.ACCOUNTS_RECEIVABLE), -rma.total, **_customer_dims(order)),
    ]
    return Plan(_date(event), f"Return {rma.number} for {order.number}", lines)


@rule(EventKind.SUPPLIER_INVOICE)
def supplier_invoice(event: PostingEvent, account: Mapper) -> Plan | None:
    """The bill clears goods received at the ordered price; price differences go to
    their own account; the supplier is owed the billed amount."""
    from apps.purchasing.models import SupplierInvoice
    from apps.purchasing.services import net_unit_price

    invoice = SupplierInvoice.objects.select_related("purchase_order", "supplier").get(
        pk=event.source_id
    )
    order = invoice.purchase_order
    rate = order.exchange_rate
    branch = order.warehouse.branch_id
    cleared = ZERO
    for line in invoice.lines.select_related("order_line"):
        cleared += line.quantity * net_unit_price(line.order_line) * rate
    payable = q_money(invoice.total * rate)
    cleared = q_money(cleared)
    lines = [
        signed(account(K.GRNI), cleared, branch_id=branch),
        signed(account(K.PURCHASE_PRICE_VARIANCE), payable - cleared, branch_id=branch),
        signed(
            account(K.ACCOUNTS_PAYABLE),
            -payable,
            supplier_id=invoice.supplier_id,
            reference=invoice.number,
            party_name=invoice.supplier.name,
            due_date=invoice.due_date,
            description=f"Bill {invoice.supplier_invoice_number}",
        ),
    ]
    return Plan(
        invoice.invoice_date,
        f"Supplier bill {invoice.number} ({invoice.supplier_invoice_number})",
        lines,
    )


@rule(EventKind.SUPPLIER_INVOICE_CANCEL)
def supplier_invoice_cancel(event: PostingEvent, account: Mapper) -> Plan | None:
    """Reverse the bill's journal. A bill cancelled before it was posted posts nothing."""
    from .models import EventStatus

    original = PostingEvent.objects.filter(
        organization_id=event.organization_id,
        kind=EventKind.SUPPLIER_INVOICE,
        source_id=event.source_id,
    ).first()
    if original is None or original.journal_id is None:
        if original is not None and original.status in (EventStatus.PENDING, EventStatus.FAILED):
            original.status = EventStatus.SKIPPED
            original.error_code, original.error = "cancelled", "Cancelled before it was posted."
            original.save(update_fields=["status", "error_code", "error"])
        return None
    journal = original.journal
    assert journal is not None
    return Plan(
        _date(event),
        f"Cancelled: {journal.memo}",
        [flip(ln) for ln in lines_of(journal)],
        reversal_of=journal,
    )
