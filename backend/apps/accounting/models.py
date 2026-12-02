"""Double-entry accounting (Phase 7, ADR-0011).

- ``Account`` is the chart of accounts. ``AccountMapping`` says which account each
  automatic posting rule uses, effective from a date, so old journals keep the
  accounts they were posted with and history stays readable.
- ``FiscalYear`` and ``Period`` (monthly). A period is open, closed (only people
  with ``accounting.lock_period`` may still post into it) or locked (nobody may).
- ``JournalEntry`` and ``JournalLine``. A journal is written as a draft and then
  posted. PostgreSQL refuses to post a journal that does not balance and refuses
  any change to a posted journal or its lines (migration 0002). Corrections are
  reversing journals.
- ``PostingEvent`` is the outbox: business operations (sales, payments, stock
  movements, supplier bills, deliveries) add a row in their own transaction and
  the posting worker turns it into one journal. ``(organization, kind,
  source_id)`` is unique on both the event and the journal, so a source event can
  never produce two journals.
- ``CashBankAccount``, ``Expense``, ``PartnerPayment`` (supplier payments and
  customer receipts, with allocations) and ``BankStatementLine`` for
  reconciliation.

Amounts are in the organization's currency. Journal lines keep four decimal
places so that inventory journals equal the stock ledger's values exactly.
"""

from __future__ import annotations

from typing import Any

from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Upper

from apps.core.decimals import AmountField
from apps.core.models import UUIDModel
from apps.customers.models import Customer
from apps.organizations.models import Branch, Organization
from apps.suppliers.models import Supplier


def LedgerAmountField(**kwargs: Any) -> models.DecimalField:  # noqa: N802
    """Journal amounts: 4 decimal places, like stock values."""
    return models.DecimalField(max_digits=20, decimal_places=4, **kwargs)


class AccountType(models.TextChoices):
    ASSET = "asset", "Asset"
    LIABILITY = "liability", "Liability"
    EQUITY = "equity", "Equity"
    INCOME = "income", "Income"
    EXPENSE = "expense", "Expense"


class AccountCategory(models.TextChoices):
    """Finer grouping used to lay out the financial statements."""

    CASH_BANK = "cash_bank", "Cash and bank"
    RECEIVABLE = "receivable", "Receivables"
    INVENTORY = "inventory", "Inventory"
    CURRENT_ASSET = "current_asset", "Other current assets"
    FIXED_ASSET = "fixed_asset", "Fixed assets"
    PAYABLE = "payable", "Payables"
    CURRENT_LIABILITY = "current_liability", "Other current liabilities"
    LONG_TERM_LIABILITY = "long_term_liability", "Long-term liabilities"
    EQUITY = "equity", "Equity"
    REVENUE = "revenue", "Revenue"
    OTHER_INCOME = "other_income", "Other income"
    COST_OF_SALES = "cost_of_sales", "Cost of sales"
    EXPENSE = "expense", "Operating expenses"


CATEGORY_TYPE: dict[str, str] = {
    AccountCategory.CASH_BANK: AccountType.ASSET,
    AccountCategory.RECEIVABLE: AccountType.ASSET,
    AccountCategory.INVENTORY: AccountType.ASSET,
    AccountCategory.CURRENT_ASSET: AccountType.ASSET,
    AccountCategory.FIXED_ASSET: AccountType.ASSET,
    AccountCategory.PAYABLE: AccountType.LIABILITY,
    AccountCategory.CURRENT_LIABILITY: AccountType.LIABILITY,
    AccountCategory.LONG_TERM_LIABILITY: AccountType.LIABILITY,
    AccountCategory.EQUITY: AccountType.EQUITY,
    AccountCategory.REVENUE: AccountType.INCOME,
    AccountCategory.OTHER_INCOME: AccountType.INCOME,
    AccountCategory.COST_OF_SALES: AccountType.EXPENSE,
    AccountCategory.EXPENSE: AccountType.EXPENSE,
}

# Accounts whose balance grows with debits.
DEBIT_NORMAL = {AccountType.ASSET, AccountType.EXPENSE}


class Account(UUIDModel):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    code = models.CharField(max_length=20)
    name = models.CharField(max_length=150)
    name_ar = models.CharField(max_length=150, blank=True)
    type = models.CharField(max_length=10, choices=AccountType.choices)
    category = models.CharField(max_length=20, choices=AccountCategory.choices)
    # Control accounts (inventory, receivables, payables, …) are written only by the
    # posting rules and payment documents, so their balances always agree with the
    # stock ledger and the open items. Manual journals cannot use them.
    is_control = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    description = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["code"]
        constraints = [
            models.UniqueConstraint("organization", Upper("code"), name="uniq_account_code"),
        ]

    def __str__(self) -> str:
        return f"{self.code} {self.name}"

    @property
    def debit_normal(self) -> bool:
        return self.type in DEBIT_NORMAL


class MappingKey(models.TextChoices):
    """What each automatic posting rule needs an account for (ADR-0011)."""

    POS_CASH = "pos_cash", "Cash taken at the tills"
    CARD_CLEARING = "card_clearing", "Card payments awaiting settlement"
    BANK = "bank", "Bank (transfers at the till)"
    GATEWAY_CLEARING = "gateway_clearing", "Online payments awaiting settlement"
    CASH_TRANSFER = "cash_transfer", "Cash paid into or out of the tills"
    CASH_OVER_SHORT = "cash_over_short", "Cash over and short"
    ACCOUNTS_RECEIVABLE = "accounts_receivable", "Customer receivables"
    ACCOUNTS_PAYABLE = "accounts_payable", "Supplier payables"
    SALES_REVENUE = "sales_revenue", "Sales of goods"
    SALES_DISCOUNTS = "sales_discounts", "Discounts given"
    SALES_RETURNS = "sales_returns", "Sales returns and refunds"
    DELIVERY_INCOME = "delivery_income", "Delivery charges"
    INVENTORY = "inventory", "Inventory"
    GOODS_IN_TRANSIT = "goods_in_transit", "Goods in transit between warehouses"
    COGS = "cogs", "Cost of goods sold"
    GRNI = "grni", "Goods received, not yet invoiced"
    ACCRUED_FREIGHT = "accrued_freight", "Freight on purchases, not yet billed"
    PURCHASE_PRICE_VARIANCE = "purchase_price_variance", "Purchase price differences"
    INVENTORY_ADJUSTMENT = "inventory_adjustment", "Stock adjustments and count differences"
    INVENTORY_WRITE_OFF = "inventory_write_off", "Damaged stock written off"
    OPENING_EQUITY = "opening_equity", "Opening balances"
    RETAINED_EARNINGS = "retained_earnings", "Retained earnings"


class AccountMapping(UUIDModel):
    """The account a rule uses from ``effective_from``. A new mapping is added rather
    than an old one changed, so journals can always be explained."""

    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    key = models.CharField(max_length=30, choices=MappingKey.choices)
    account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="mappings")
    effective_from = models.DateField()
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )

    class Meta:
        ordering = ["key", "-effective_from"]
        constraints = [
            models.UniqueConstraint(
                "organization", "key", "effective_from", name="uniq_mapping_per_day"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.key} → {self.account_id} from {self.effective_from}"


class FiscalYear(UUIDModel):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    name = models.CharField(max_length=30)
    start_date = models.DateField()
    end_date = models.DateField()

    class Meta:
        ordering = ["-start_date"]
        constraints = [
            models.UniqueConstraint("organization", "start_date", name="uniq_fiscal_year_start"),
            models.CheckConstraint(
                condition=Q(end_date__gt=F("start_date")), name="fiscal_year_dates"
            ),
        ]

    def __str__(self) -> str:
        return self.name


class PeriodStatus(models.TextChoices):
    OPEN = "open", "Open"
    CLOSED = "closed", "Closed"
    LOCKED = "locked", "Locked"


class Period(UUIDModel):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    fiscal_year = models.ForeignKey(FiscalYear, on_delete=models.PROTECT, related_name="periods")
    number = models.PositiveSmallIntegerField()
    name = models.CharField(max_length=30)
    start_date = models.DateField()
    end_date = models.DateField()
    status = models.CharField(
        max_length=10, choices=PeriodStatus.choices, default=PeriodStatus.OPEN
    )
    closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    closed_at = models.DateTimeField(null=True, blank=True)
    locked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    locked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["start_date"]
        constraints = [
            models.UniqueConstraint("organization", "start_date", name="uniq_period_start"),
            models.UniqueConstraint("fiscal_year", "number", name="uniq_period_number"),
            models.CheckConstraint(condition=Q(end_date__gte=F("start_date")), name="period_dates"),
        ]

    def __str__(self) -> str:
        return self.name


class JournalStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    POSTED = "posted", "Posted"


class JournalKind(models.TextChoices):
    AUTOMATIC = "automatic", "Automatic"
    MANUAL = "manual", "Manual"
    REVERSAL = "reversal", "Reversal"
    DOCUMENT = "document", "Payment or expense"


class JournalEntryQuerySet(models.QuerySet["JournalEntry"]):
    def update(self, **kwargs: object) -> int:
        raise PermissionError("Journals change only through apps.accounting.posting.")


class JournalEntry(UUIDModel):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    # Given when the journal is posted (``JV-000001``); drafts have none.
    number = models.CharField(max_length=30, blank=True)
    date = models.DateField()
    period = models.ForeignKey(Period, on_delete=models.PROTECT, related_name="journals")
    kind = models.CharField(max_length=10, choices=JournalKind.choices)
    status = models.CharField(
        max_length=10, choices=JournalStatus.choices, default=JournalStatus.DRAFT
    )
    # The business event this journal records, e.g. ("pos_sale", <sale id>, "INV-DOH-000012").
    source_type = models.CharField(max_length=30, blank=True)
    source_id = models.CharField(max_length=64, blank=True)
    source_number = models.CharField(max_length=60, blank=True)
    memo = models.CharField(max_length=300)
    currency = models.CharField(max_length=3)
    total = LedgerAmountField(default=0)  # sum of debits (= sum of credits)
    reversal_of = models.OneToOneField(
        "self", on_delete=models.PROTECT, null=True, blank=True, related_name="reversed_by"
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    posted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    posted_at = models.DateTimeField(null=True, blank=True)

    objects = JournalEntryQuerySet.as_manager()

    class Meta:
        ordering = ["-date", "-number"]
        constraints = [
            models.UniqueConstraint(
                "organization", "number", condition=~Q(number=""), name="uniq_journal_number"
            ),
            # One journal per source event: the database refuses duplicates.
            models.UniqueConstraint(
                "organization",
                "source_type",
                "source_id",
                condition=~Q(source_type=""),
                name="uniq_journal_source",
            ),
            models.CheckConstraint(
                condition=Q(status="draft") | ~Q(number=""), name="posted_journal_has_number"
            ),
            models.CheckConstraint(condition=Q(total__gte=0), name="journal_total_gte_0"),
        ]
        indexes = [models.Index(fields=["organization", "status", "date"])]

    def __str__(self) -> str:
        return self.number or f"Draft {str(self.pk)[:8]}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        if (
            not self._state.adding
            and type(self).objects.filter(pk=self.pk, status=JournalStatus.POSTED).exists()
        ):
            raise PermissionError("Posted journals are immutable. Post a reversal instead.")
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> Any:
        if self.status == JournalStatus.POSTED:
            raise PermissionError("Posted journals are immutable. Post a reversal instead.")
        return super().delete(*args, **kwargs)


class JournalLine(models.Model):
    id = models.BigAutoField(primary_key=True)
    entry = models.ForeignKey(JournalEntry, on_delete=models.CASCADE, related_name="lines")
    line_no = models.PositiveIntegerField()
    account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="lines")
    debit = LedgerAmountField(default=0)
    credit = LedgerAmountField(default=0)
    description = models.CharField(max_length=300, blank=True)
    # Dimensions. ``branch`` doubles as the cost centre.
    branch = models.ForeignKey(
        Branch, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    customer = models.ForeignKey(
        Customer, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    supplier = models.ForeignKey(
        Supplier, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    # Open item on a receivable or payable: the document it belongs to (order,
    # supplier bill, debit note or unallocated payment number), its party label and
    # due date. Payments allocated to the document carry the same reference.
    reference = models.CharField(max_length=60, blank=True)
    party_name = models.CharField(max_length=200, blank=True)
    due_date = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["line_no"]
        constraints = [
            models.UniqueConstraint("entry", "line_no", name="uniq_journal_line_no"),
            models.CheckConstraint(
                condition=(Q(debit__gt=0) & Q(credit=0)) | (Q(credit__gt=0) & Q(debit=0)),
                name="journal_line_one_side",
            ),
        ]
        indexes = [
            models.Index(fields=["account", "entry"]),
            models.Index(fields=["account", "reference"]),
        ]

    def __str__(self) -> str:
        return f"{self.entry} #{self.line_no}"

    @property
    def amount(self) -> Any:
        """Signed: debit positive."""
        return self.debit - self.credit


class EventKind(models.TextChoices):
    STOCK = "stock", "Stock movements"
    POS_SALE = "pos_sale", "Till sale"
    SALE_RETURN = "sale_return", "Till return and refund"
    CASH_MOVEMENT = "cash_movement", "Cash paid in or out"
    SESSION_CLOSE = "session_close", "Till count difference"
    ONLINE_PAYMENT = "online_payment", "Online payment"
    ONLINE_REFUND = "online_refund", "Online refund"
    DELIVERY = "delivery", "Delivered online order"
    PICKUP = "pickup", "Collected online order"
    SUPPLIER_INVOICE = "supplier_invoice", "Supplier bill"
    SUPPLIER_INVOICE_CANCEL = "supplier_invoice_cancel", "Cancelled supplier bill"
    SALES_INVOICE = "sales_invoice", "Customer invoice on account"
    CREDIT_NOTE = "credit_note", "Customer credit note"
    ONLINE_RETURN = "online_return", "Online order return"


class EventStatus(models.TextChoices):
    PENDING = "pending", "Waiting to post"
    POSTED = "posted", "Posted"
    FAILED = "failed", "Needs attention"
    SKIPPED = "skipped", "Nothing to post"


class PostingEvent(models.Model):
    """Outbox row written in the same transaction as the business operation."""

    id = models.BigAutoField(primary_key=True)
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    kind = models.CharField(max_length=30, choices=EventKind.choices)
    source_id = models.CharField(max_length=64)
    source_number = models.CharField(max_length=60, blank=True)
    occurred_at = models.DateTimeField()
    payload = models.JSONField(default=dict, blank=True)
    status = models.CharField(
        max_length=10, choices=EventStatus.choices, default=EventStatus.PENDING
    )
    attempts = models.PositiveIntegerField(default=0)
    error_code = models.CharField(max_length=40, blank=True)
    error = models.CharField(max_length=300, blank=True)
    # Set by an accountant who moves a late event into an open period.
    post_on = models.DateField(null=True, blank=True)
    journal = models.OneToOneField(
        JournalEntry, on_delete=models.PROTECT, null=True, blank=True, related_name="event"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    processed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-id"]
        constraints = [
            models.UniqueConstraint(
                "organization", "kind", "source_id", name="uniq_posting_event_source"
            ),
        ]
        indexes = [models.Index(fields=["status", "id"])]

    def __str__(self) -> str:
        return f"{self.kind}:{self.source_id}"


class CashBankKind(models.TextChoices):
    CASH = "cash", "Cash"
    BANK = "bank", "Bank account"
    CLEARING = "clearing", "Clearing account"


class CashBankAccount(UUIDModel):
    """A place money is kept. Payments and expenses are paid from or into one, and
    bank statements are reconciled against its ledger account."""

    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    name = models.CharField(max_length=100)
    kind = models.CharField(max_length=10, choices=CashBankKind.choices)
    account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="+")
    branch = models.ForeignKey(
        Branch, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    bank_name = models.CharField(max_length=100, blank=True)
    # Last digits or IBAN shown on statements, never full card data.
    account_reference = models.CharField(max_length=40, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint("organization", Upper("name"), name="uniq_cash_bank_name"),
        ]

    def __str__(self) -> str:
        return self.name


class DocumentStatus(models.TextChoices):
    POSTED = "posted", "Posted"
    VOIDED = "voided", "Voided"


class Expense(UUIDModel):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    number = models.CharField(max_length=30)
    date = models.DateField()
    branch = models.ForeignKey(
        Branch, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="+")
    paid_from = models.ForeignKey(CashBankAccount, on_delete=models.PROTECT, related_name="+")
    supplier = models.ForeignKey(
        Supplier, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    amount = AmountField()
    description = models.CharField(max_length=300)
    reference = models.CharField(max_length=60, blank=True)
    status = models.CharField(
        max_length=10, choices=DocumentStatus.choices, default=DocumentStatus.POSTED
    )
    journal = models.OneToOneField(
        JournalEntry, on_delete=models.PROTECT, related_name="expense", null=True
    )
    void_journal = models.OneToOneField(
        JournalEntry, on_delete=models.PROTECT, related_name="+", null=True, blank=True
    )
    void_reason = models.CharField(max_length=200, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        ordering = ["-date", "-number"]
        constraints = [
            models.UniqueConstraint("organization", "number", name="uniq_expense_number"),
            models.CheckConstraint(condition=Q(amount__gt=0), name="expense_amount_gt_0"),
        ]

    def __str__(self) -> str:
        return self.number


class PaymentDirection(models.TextChoices):
    SUPPLIER_PAYMENT = "supplier_payment", "Payment to a supplier"
    CUSTOMER_RECEIPT = "customer_receipt", "Receipt from a customer"


class PartnerPayment(UUIDModel):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    number = models.CharField(max_length=30)
    direction = models.CharField(max_length=20, choices=PaymentDirection.choices)
    supplier = models.ForeignKey(
        Supplier, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    customer = models.ForeignKey(
        Customer, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    date = models.DateField()
    cash_bank = models.ForeignKey(CashBankAccount, on_delete=models.PROTECT, related_name="+")
    amount = AmountField()
    unallocated = AmountField(default=0)
    reference = models.CharField(max_length=60, blank=True)
    note = models.CharField(max_length=300, blank=True)
    status = models.CharField(
        max_length=10, choices=DocumentStatus.choices, default=DocumentStatus.POSTED
    )
    journal = models.OneToOneField(
        JournalEntry, on_delete=models.PROTECT, related_name="partner_payment", null=True
    )
    void_journal = models.OneToOneField(
        JournalEntry, on_delete=models.PROTECT, related_name="+", null=True, blank=True
    )
    void_reason = models.CharField(max_length=200, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        ordering = ["-date", "-number"]
        constraints = [
            models.UniqueConstraint("organization", "number", name="uniq_partner_payment_number"),
            models.CheckConstraint(condition=Q(amount__gt=0), name="partner_payment_gt_0"),
            models.CheckConstraint(
                condition=Q(unallocated__gte=0, unallocated__lte=F("amount")),
                name="partner_payment_unallocated_range",
            ),
            models.CheckConstraint(
                condition=(
                    Q(direction="supplier_payment", supplier__isnull=False, customer__isnull=True)
                    | Q(direction="customer_receipt", customer__isnull=False, supplier__isnull=True)
                ),
                name="partner_payment_party",
            ),
        ]

    def __str__(self) -> str:
        return self.number


class PaymentAllocation(UUIDModel):
    payment = models.ForeignKey(
        PartnerPayment, on_delete=models.CASCADE, related_name="allocations"
    )
    reference = models.CharField(max_length=60)  # the open item's document number
    amount = AmountField()

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.UniqueConstraint("payment", "reference", name="uniq_allocation_reference"),
            models.CheckConstraint(condition=Q(amount__gt=0), name="allocation_amount_gt_0"),
        ]


class BankStatementLine(UUIDModel):
    """One line of a bank statement, entered or imported, and the journal line it
    was matched to. Matching never changes the journal."""

    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    cash_bank = models.ForeignKey(
        CashBankAccount, on_delete=models.PROTECT, related_name="statement_lines"
    )
    date = models.DateField()
    description = models.CharField(max_length=200)
    reference = models.CharField(max_length=60, blank=True)
    amount = AmountField()  # money in positive, money out negative
    matched_line = models.OneToOneField(
        JournalLine, on_delete=models.PROTECT, null=True, blank=True, related_name="statement_line"
    )
    matched_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    matched_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        ordering = ["date", "created_at"]
        constraints = [
            models.CheckConstraint(condition=~Q(amount=0), name="statement_line_not_zero"),
        ]
