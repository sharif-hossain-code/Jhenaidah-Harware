# Accounting policy (draft for the accountant's review)

Status: **draft, not approved.** This describes what the system posts today so that it
can keep books from day one. The chart of accounts and the posting mappings below are a
reasonable starting point for a building-materials trader in Qatar, chosen by the
development team. They are **not** an approved accounting policy. The business's
accountant must review this document and the scenarios in "Scenarios to validate" and
either approve it or say what to change before the system's books are used for real
reporting (Phase 7 gate). Accounts and mappings can be changed in **Accounting → Chart of
accounts** without code changes.

Design decisions behind this document are in ADR-0011 (`docs/architecture/ARCHITECTURE_DECISIONS.md`).

## 1. General principles

- **Double entry.** Every journal has at least two lines, debits equal credits, and the
  total is above zero. The database refuses to post anything else (trigger in
  `accounting/migrations/0002_journal_integrity.py`).
- **Posted is final.** A posted journal and its lines cannot be changed or deleted, by
  the application or by SQL. A mistake is corrected with a reversing journal, which
  links to the original, so both stay in the audit history.
- **Currency.** Books are kept in QAR. Supplier bills in another currency are posted at
  the purchase order's exchange rate.
- **Precision.** Journal lines keep 4 decimal places so that inventory in the ledger
  equals the stock ledger's value exactly. Reports show 2 decimal places.
- **Tax.** Qatar has no VAT today; no tax accounts are used.
- **Cost centres.** The branch is recorded on each line where it is known and is the
  cost-centre dimension (profit and loss by branch).
- **Basis.** Accrual. Revenue is recognised when goods are handed to the customer
  (till sale, delivery or collection), not when an online order is paid.
- **Business day.** Dates are Qatar local dates (Asia/Qatar).

## 2. Starting chart of accounts

Control accounts (marked ✱) can only be posted from their documents, never by a manual
journal, so they always agree with their sub-ledgers.

| Code | Account | Category |
|---|---|---|
| 1000 | Cash on hand | Cash and bank |
| 1010 | Card settlements clearing | Cash and bank |
| 1020 | Online payments clearing | Cash and bank |
| 1030 | Bank current account | Cash and bank |
| 1040 | Till cash transfers | Other current assets |
| 1100 ✱ | Accounts receivable | Receivables |
| 1200 ✱ | Inventory | Inventory |
| 1210 ✱ | Goods in transit | Inventory |
| 1300 | Prepaid expenses | Other current assets |
| 1500 | Fixed assets | Fixed assets |
| 2000 ✱ | Accounts payable | Payables |
| 2010 ✱ | Goods received not invoiced | Other current liabilities |
| 2020 | Accrued freight | Other current liabilities |
| 2100 | Accrued expenses | Other current liabilities |
| 3000 | Owner's capital | Equity |
| 3100 | Opening balances | Equity |
| 3200 | Retained earnings | Equity |
| 4000 | Sales of goods | Revenue |
| 4010 | Sales discounts | Revenue (contra) |
| 4020 | Sales returns | Revenue (contra) |
| 4100 | Delivery charges | Revenue |
| 4900 | Other income | Other income |
| 5000 | Cost of goods sold | Cost of sales |
| 5010 | Purchase price differences | Cost of sales |
| 5020 | Inventory adjustments | Cost of sales |
| 5030 | Stock written off | Cost of sales |
| 6000–6900 | Operating expenses (salaries, rent, utilities, fuel, cash over/short, general) | Operating expenses |

Cash and bank accounts used for payments: Till cash (1000), Card settlements (1010),
Online payments (1020), Main bank account (1030).

## 3. Posting mappings

Automatic postings never name an account directly. They use a mapping key, and the
accountant chooses which account each key posts to. Mappings are dated: a change applies
from its date and earlier journals keep the accounts they were posted to.

| Key | Default account |
|---|---|
| Till cash | 1000 |
| Card clearing | 1010 |
| Online payment clearing | 1020 |
| Bank | 1030 |
| Till cash transfers | 1040 |
| Accounts receivable | 1100 |
| Inventory | 1200 |
| Goods in transit | 1210 |
| Accounts payable | 2000 |
| Goods received not invoiced | 2010 |
| Accrued freight | 2020 |
| Opening balances | 3100 |
| Retained earnings | 3200 |
| Sales revenue | 4000 |
| Sales discounts | 4010 |
| Sales returns | 4020 |
| Delivery income | 4100 |
| Cost of goods sold | 5000 |
| Purchase price differences | 5010 |
| Inventory adjustments | 5020 |
| Inventory written off | 5030 |
| Cash over/short | 6400 |

## 4. What each business event posts

Dr = debit, Cr = credit. "Value" is the stock ledger's value of the movement (weighted
average cost, ADR-0007).

### Stock (every valued stock movement)

| Movement | Entry |
|---|---|
| Opening balance | Dr Inventory, Cr Opening balances |
| Purchase receipt | Dr Inventory, Cr Goods received not invoiced (goods) and Cr Accrued freight (landed freight) |
| Return to supplier | Dr Accounts payable (the supplier, referenced by the return number, a debit note), Cr Inventory |
| Transfer dispatched / received | Dr Goods in transit, Cr Inventory, then the opposite at the receiving branch |
| Adjustment, stocktake difference | Inventory against Inventory adjustments |
| Write-off | Dr Inventory written off, Cr Inventory |
| Sale issue (till or delivery) | Dr Cost of goods sold, Cr Inventory |
| Customer return to stock | Dr Inventory, Cr Cost of goods sold |
| Damaged, quarantined, released | Inventory to Inventory (status change only; no profit effect) |

A reversal of a stock movement posts against the same counter account as the movement
it reverses.

### Till (POS)

| Event | Entry |
|---|---|
| Sale | Dr Till cash / Card clearing / Bank by payment method; Dr Sales discounts (discount given); Cr Sales (before discount) |
| Return | Dr Sales returns, Cr the refund method's account |
| Cash paid in / out | Till cash against Till cash transfers |
| Session closed with a counted difference | Till cash against Cash over/short |

### Online orders and delivery

| Event | Entry |
|---|---|
| Online payment received | Dr Online payment clearing, Cr Accounts receivable (customer, order number). Until delivery this credit is money owed back to the customer, not revenue |
| Delivery confirmed | Dr Accounts receivable; Cr Sales for the goods handed over; on the first delivery of the order also Cr Delivery charges with the order's delivery fee |
| Order collected at the branch | Dr Accounts receivable; Cr Sales (order subtotal) and Cr Delivery charges (if any) |
| Refund before hand-over | Dr Accounts receivable, Cr Online payment clearing |

Partial deliveries recognise revenue in proportion to the quantity handed over, with
cumulative rounding, so a fully delivered order recognises exactly its goods total and
the delivery fee is taken once.

### Purchasing and suppliers

| Event | Entry |
|---|---|
| Supplier bill matched or accepted (posted at the bill date) | Dr Goods received not invoiced (billed quantity × ordered net price × rate); Dr/Cr Purchase price differences (the rest); Cr Accounts payable (supplier, bill number, due date) |
| Posted bill cancelled | Reversal of the bill's journal |
| Payment to a supplier | Dr Accounts payable (allocated to bills, the rest unallocated), Cr the cash or bank account |

### Customers, expenses and cash

| Event | Entry |
|---|---|
| Receipt from a customer | Dr cash or bank, Cr Accounts receivable |
| Expense | Dr the expense account, Cr the cash or bank account it was paid from |
| Expense or payment voided | Reversal of its journal |
| Manual journal | As entered by the accountant (not to control accounts) |

## 5. Periods and closing

- A fiscal year has 12 monthly periods. A period is **open**, **closed** (no postings;
  a user with `accounting.lock_period` may still post a late item into it on purpose,
  or reopen it) or **locked** (final; nothing can be posted, and it cannot be reopened).
- A period cannot be closed while automatic postings for it are waiting or failed or
  while draft journals are dated in it. A period can only be locked when it and every
  earlier period are closed.
- If an automatic posting falls in a closed period, it fails with a clear reason and
  waits on **Automatic postings**. Someone with `accounting.lock_period` decides: post it
  into the closed period, or post it on a later date in an open period.
- Year-end closing of profit to retained earnings is not automated yet. The balance
  sheet shows profit to date as a separate equity line.

## 6. Receivables, payables and allocation

- Receivables and payables are tracked by party and document reference (order number,
  bill number, return number). Ageing is by due date, or by document date when there is
  no due date: not due, 1–30, 31–60, 61–90 and over 90 days.
- A payment is allocated to open documents of the same party. It can never be allocated
  above a document's balance or above the payment. What is not allocated stays on the
  party's account as a credit.
- Credit sales to trade customers are not built yet (Phase 8). Today customer
  receivables come from online orders only.

## 7. Bank reconciliation

Statement lines are entered for a cash or bank account and matched one to one with
ledger lines of the same amount. Matching never changes a journal. The reconciliation
shows ledger balance, statement balance, and the unmatched items that explain the
difference.

## 8. Scenarios to validate (Phase 7 gate)

The accountant should check each of these against the system's journals and reports:

1. A cash till sale with a discount, and a card till sale.
2. A till return refunded in cash, and a till count with a shortage.
3. An online order paid, partly delivered, then fully delivered, with a delivery fee.
4. An online order refunded before it leaves the warehouse.
5. A purchase order received, then billed at a different price, then paid.
6. Goods returned to a supplier after the bill.
7. A stock transfer between branches, a stocktake difference and a write-off.
8. An expense paid from the bank, then voided.
9. A manual journal posted and reversed.
10. A month closed and locked; a late posting into it refused, then posted on a later date.
11. Trial balance, profit and loss, balance sheet, ageing and supplier statement for the
    month, and the inventory and source reconciliations.

Sign-off: ____________________ (accountant)  Date: __________
