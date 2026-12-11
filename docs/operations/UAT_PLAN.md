# User acceptance test plan and sign-off

The business tests the system on the **staging** server, with its own products and a
copy of its customers, before go-live. Each scenario is run by someone in the role named,
who records pass or fail. A failure is logged with the request id shown on screen and
fixed before sign-off. **Go-live needs every critical scenario passed and the owner's
signature** (the Phase 10 gate).

Automated versions of most scenarios already pass on every change:

- the backend suite;
- the cross-phase business scenario, `backend/tests/test_business_scenario.py`;
- the browser suite in `frontend/e2e/`, also run against a production build.

UAT checks the same flows with real people, devices and data.

## Scenarios

| # | Scenario | Role | Critical | Result | Tester | Date |
|---|---|---|---|---|---|---|
| 1 | Sign in; wrong password is refused; sign out | Everyone | Yes | | | |
| 2 | Open a register, sell cement and tiles for cash, print the receipt, close the register with a counted difference | Cashier, Branch manager | Yes | | | |
| 3 | Split payment (card and cash); duplicate press of Pay does not charge twice | Cashier | Yes | | | |
| 4 | Discount above the cashier's limit needs a manager at the till | Cashier, Branch manager | Yes | | | |
| 5 | Refund part of a sale; the item goes to quarantine; stock team inspects it back to stock | Cashier, Branch manager, Inventory manager | Yes | | | |
| 6 | Trade sale on account within credit; over-limit order refused; manager override with a reason | Salesperson, Branch manager | Yes | | | |
| 7 | Quotation with discount approval, PDF, conversion to an order, partial invoice | Salesperson, Branch manager | Yes | | | |
| 8 | Purchase order for 100 boxes of tiles, received into Warehouse A with one damaged box; supplier invoice matched | Procurement officer, Warehouse supervisor, Accountant | Yes | | | |
| 9 | The section 14 scenario: after 8, an online order of 10 boxes and a till sale of 5 leave 85 available (less any damaged); journals and audit records appear once | Several | Yes | | | |
| 10 | Online order paid in the sandbox, picked, delivered with proof; customer emails received | Shop customer, Warehouse, Delivery staff | Yes | | | |
| 11 | Online return within the window: authorise, receive, inspect, refund | Branch manager, Inventory manager | Yes | | | |
| 12 | Transfer between warehouses; stocktake with second-person approval | Inventory manager | Yes | | | |
| 13 | Warranty claim on a sold item, decision and completion | Cashier, Branch manager | No | | | |
| 14 | Branch manager of Doha cannot see another branch's sales, stock or staff | Branch manager | Yes | | | |
| 15 | Cashier cannot see costs, reports or other branches | Cashier | Yes | | | |
| 16 | Month end: postings all posted, reconciliations agree, trial balance balances, month closed | Accountant | Yes | | | |
| 17 | Customer statement and ageing match expectations for three real customers | Accountant | Yes | | | |
| 18 | Employee added, attendance corrected, leave approved; HR does not see pay | HR manager, Branch manager | No | | | |
| 19 | Payroll record worked out by the accountant and approved by the owner; the notice says it is not statutory payroll | Accountant, Owner | No | | | |
| 20 | Dashboards and reports match the figures the owner expects for a test week; export to XLSX and PDF | Owner | Yes | | | |
| 21 | Arabic shop pages read correctly (native speaker) | Owner's reviewer | No | | | |
| 22 | Release and rollback rehearsal on staging: deploy a new version, roll back to the previous one (MONITORING_AND_INCIDENTS.md) | Operations | Yes | | | |
| 23 | Restore check of last night's staging backup passes | Operations | Yes | | | |
| 24 | Till hardware in the branch: receipt printer, cash drawer, barcode scanner (on hold at the owner's request) | Branch manager | When the hardware test resumes | | | |

## Defects found in UAT

| # | Scenario | What happened | Request id | Severity | Fixed in | Retested |
|---|---|---|---|---|---|---|
| | | | | | | |

## Training attendance

| Name | Role | Branch | Trained on (date) | Signature |
|---|---|---|---|---|
| | | | | |

## Sign-off

I have reviewed the results above. Every critical scenario has passed, no critical
security or data-integrity defect is open, the backup restore has been demonstrated, and
monitoring and alerting are active on the production server.

| | Name | Signature | Date |
|---|---|---|---|
| Business owner (go-live approval) | | | |
| Accountant (accounting scenarios) | | | |
