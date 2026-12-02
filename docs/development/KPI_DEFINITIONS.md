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

