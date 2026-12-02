# KPI and report definitions

Every figure on a dashboard, report or payroll record is defined here: what it counts, which records it reads, and how it is filtered. Amounts are QAR with two decimals, rounded half up. Dates are business days in Asia/Qatar (`BUSINESS_TIME_ZONE`); timestamps are stored in UTC.

## Payroll records (Phase 9, ADR-0015)

Payroll records are **not statutory payroll** and not WPS files.

| Figure | Definition | Source |
|---|---|---|
| Days employed | Calendar days in the month between the hire date and the last day (or month end) | `Employee.hire_date`, `end_date` |
| Base pay | Base salary × days employed ÷ days in the month (the full salary when employed all month) | Pay terms current at the month end |
| Earnings, deductions | Sum of the fixed amounts of earning and deduction components on those pay terms | `CompensationLine` |
| Unpaid leave days | Days of approved leave of an unpaid type that fall in the month | `LeaveRequest` (approved), `LeaveType.paid = false` |
| Unpaid leave | Base salary ÷ the run's day basis × unpaid leave days | `PayrollRun.days_basis` |
| Commission sales | Till sales completed by the employee's login in the month (sale total) − refunds of those sales made in the month + invoices in the month of sales orders the login created − credit notes in the month on those invoices; never below zero | `Sale.completed_by`, `SaleReturn.refund_total`, `SalesInvoice` via `SalesOrder.created_by`, `SalesCreditNote` |
| Commission | Commission sales × the commission rate ÷ 100 | Pay terms |
| Net | Base pay + earnings + commission − deductions − unpaid leave (never below zero; a database check keeps it adding up) | `Payslip` |

## Common rules for reports and dashboards

- **Period.** `date_from` to `date_to`, both included, as Qatar business days (default: the first of this month to today; at most two years). Timestamps are compared with the UTC bounds of those days.
- **Scope.** Each report needs `reports.view` and the permission of its area. Rows are limited to the branches or warehouses where the user holds that permission. Reports that show cost (`products.view_cost`) or ledger balances are organization-wide. Rows never come from the browser's own sums.
- **Exports.** CSV, XLSX and PDF hold exactly the rows and totals of the on-screen report. They need `reports.export`, and each export is audited (`report.exported`). Text that a spreadsheet would read as a formula is prefixed with an apostrophe.
- **Dashboards** reuse the report calculations, so a dashboard figure always equals the total of the report it links to (tested).

## Sales

| Figure | Definition | Source records |
|---|---|---|
| Till sales | Completed till sales, by completion time; amount = sale total after discounts | `Sale` (status completed, `completed_at`) |
| Till refunds | Till returns by the time they were made; amount = refund paid | `SaleReturn.refund_total`, `created_at` |
| Online sales | Online orders with money received, by the time payment was confirmed; amount = order total including delivery | `OnlineOrder` (`paid_total > 0`, `confirmed_at`) |
| Online refunds | Provider refunds that succeeded, by completion time | `PaymentRefund` (succeeded, `completed_at`) |
| Trade sales | Customer invoices on account, by invoice date | `SalesInvoice.total`, `date` |
| Trade credits | Credit notes by date | `SalesCreditNote.total`, `date` |
| Net sales | Sales − refunds and credits, per channel and day | Sales summary |
| Documents | Number of sales documents (till sales, paid online orders, invoices) | Sales summary |
| Average till sale | Till sales total ÷ number of till sales | Sales dashboard |
| Sales by employee | Till sales the login completed, less refunds of those sales; plus invoices of sales orders the login created, less credit notes on them | `Sale.completed_by`, `SalesOrder.created_by` |
| Refunds and credit notes | One row per till refund, online refund and credit note in the period | As above |

Sales summary is an operational view of money taken. The posted revenue in the ledger recognises online sales at hand-over, so the two differ while orders are paid but not yet handed over; the accounting source reconciliation explains that difference.

## Product profitability

| Figure | Definition | Source records |
|---|---|---|
| Revenue | Till sale lines (completed in the period) − till return lines + trade invoice lines − credit note lines + lines of online orders fully handed over in the period − online return lines refunded in the period | `SaleLine`, `SaleReturnLine`, `SalesInvoiceLine`, `SalesCreditNoteLine`, `OnlineOrderLine`, `ReturnRequestLine` |
| Quantity sold, cost | − (sales issues of sales documents + customer returns of returns and credit notes) posted in the period, in base units and at the cost the stock ledger used | `StockMovement` (`sales_issue` for `sale`, `online_order`, `delivery`, `sales_invoice`; `customer_return` for `sale_return`, `return_request`, `credit_note`) |
| Gross margin, margin % | Revenue − cost; margin ÷ revenue × 100 | |

Warranty replacements are not sales and are left out. An online order delivered in parts over two periods has its cost in each period but its revenue when the order completes.

## Stock

| Figure | Definition | Source records |
|---|---|---|
| On hand, reserved, quarantine, damaged | Current quantities in base units per warehouse and item | `StockBalance` |
| Value | Sum of the movement ledger's values per warehouse and item; the total equals the stock ledger value used by the inventory reconciliation (tested) | `StockMovement.value` |
| Average cost | Value ÷ (on hand + quarantine + damaged) | |
| Low stock | Reorder rules whose available quantity (on hand − reserved) is below the minimum; short by = minimum − available | `ReorderRule`, `StockBalance` |
| Slow-moving | Items with stock on hand and no sales issue in the last *N* days (default 90); "Never" when never sold from that warehouse | `StockMovement` (`sales_issue`) |
| Units waiting for inspection, damaged units | Sum of quarantine and damaged quantities | `StockBalance` |

## Purchasing

| Figure | Definition | Source records |
|---|---|---|
| Orders approved, ordered | Purchase orders approved in the period; value = quantity × price × (1 − discount) × exchange rate | `PurchaseOrderLine`, `PurchaseOrder.approved_at` |
| Received at cost | Goods receipts in the period at landed cost in QAR | `GoodsReceiptLine.value`, `GoodsReceipt.received_at` |
| Bills, billed | Supplier invoices dated in the period, not cancelled, × the order's exchange rate | `SupplierInvoice` |
| Returned | Supplier returns in the period at cost | `SupplierReturnLine.value` |
| Still to receive | For approved and partly received orders: (ordered − received − rejected) × price × (1 − discount) × exchange rate | `PurchaseOrderLine` |

## Customers and finance

| Figure | Definition | Source records |
|---|---|---|
| Owed by customers, ageing | Open receivable items in the posted ledger as at the end date, aged by due date: not yet due, 1–30, 31–60, 61–90, over 90 days | `apps.accounting.reports.ageing("receivable")` |
| Overdue | Owed − not yet due | |
| New customers | Customers created in the period | `Customer.created_at` |
| Accounts on hold | Customers with a credit hold now | `Customer.credit_hold` |
| Revenue, gross profit, expenses, net profit | The posted profit and loss for the period | `apps.accounting.reports.profit_and_loss` |
| Gross margin % | Gross profit ÷ revenue × 100 | |
| Owed to suppliers | Open payable items as at the end date | `ageing("payable")` |

## Warranty

| Figure | Definition | Source records |
|---|---|---|
| Claims | Claims taken in during the period, in branches the user may see | `WarrantyClaim.created_at` |
| Days open | Days from intake to completion (or to today while open) | |
| Average days to complete | Mean days open of completed claims | |
