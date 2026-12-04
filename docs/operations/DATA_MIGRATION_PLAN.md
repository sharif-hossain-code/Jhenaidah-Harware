# Data import and migration plan

How the business's existing data moves into the ERP before go-live. The order matters:
each step needs the one before it. Every import is **checked first and saved only when
the whole file is valid**, and every saved import is audited.

## Order

| # | What | How | Who checks it |
|---|---|---|---|
| 1 | Organization, branches, warehouses, stock locations | Entered on the ERP's **Organization**, **Branches** and **Warehouses** screens | Owner |
| 2 | Staff logins and roles | **Users** and **Roles** screens (see the permission matrix) | Owner |
| 3 | Chart of accounts and fiscal year | `manage.py setup_accounting <org>`, after the accountant approves `docs/accounting/ACCOUNTING_POLICY.md` | Accountant |
| 4 | Categories, brands, units | ERP **Catalogue** screens | Inventory manager |
| 5 | Products, variants, barcodes, prices | **Products → Import** (CSV or XLSX; download the export to see the columns). Try with "check only" first | Inventory manager, Branch manager for prices |
| 6 | Suppliers | `manage.py import_data suppliers` | Procurement officer |
| 7 | Customers, with credit limits and terms | `manage.py import_data customers` | Accountant (credit), Salesperson |
| 8 | Opening stock per warehouse, at cost | `manage.py import_data opening-stock`, after a physical count on the cut-over day | Inventory manager and accountant |
| 9 | Opening balances: customer and supplier balances, bank, cash, equity | Opening journals entered by the accountant on **Accounting → Journals**, per customer and supplier so that statements and ageing start right | Accountant |
| 10 | Price lists and promotions | ERP **Price lists** | Owner |

Not migrated: past sales, invoices and purchase history. They stay in the old system or
spreadsheets for reference, and reports start on the go-live day.

## The import command

```bash
P="docker compose -f docker-compose.prod.yml --env-file .env.production"
# Copy the file into the backend container, then check it:
$P cp customers.xlsx backend:/tmp/customers.xlsx
$P exec backend python manage.py import_data customers /tmp/customers.xlsx \
    --organization jhenaidah --user owner
# Fix any rows it lists, then save:
$P exec backend python manage.py import_data customers /tmp/customers.xlsx \
    --organization jhenaidah --user owner --commit
```

`--user` is the person recorded in the audit log. Running a customer or supplier file
again updates the records with the same code instead of duplicating them. Opening stock
is accepted once per item and warehouse.

## File layouts

The first row is the header (lower case). Templates are in `docs/operations/import-templates/`.

**suppliers:** `code` (required, unique, letters, digits, `.`, `_`, `-`, up to 20), `name` (required), `name_ar`, `currency` (default QAR), `phone`, `email`, `address`, `tax_number`, `payment_terms_days` (0 to 365).

**customers:** `code` (required), `name` (required), `name_ar`, `customer_type` (retail, wholesale, contractor, construction or corporate; default retail), `phone`, `email`, `commercial_registration`, `tax_number`, `credit_limit` (QAR, default 0), `payment_terms_days`. Credit limits and terms are recorded in each customer's credit history with the reason "Imported at go-live".

**opening-stock:** `warehouse` (warehouse code), `sku`, `quantity` (in the product's base unit, for example m² for tiles and bags for cement), `unit_cost` (QAR per base unit). The import posts an *opening stock* movement into the warehouse's default location. The accounting outbox posts it to inventory against opening equity (`docs/accounting/ACCOUNTING_POLICY.md`). Lot- and serial-tracked items are refused here: count them in with a stocktake so that each lot or serial is recorded.

## Cut-over weekend

1. **Friday after closing:** final export from the old system; physical count in every warehouse.
2. Import steps 5 to 8, checking each file first. Compare the totals with the old system:
   - number of products;
   - number of customers and their total credit limits;
   - stock value per warehouse: **Reports → Stock valuation** against the old valuation.
3. The accountant enters the opening balances (step 9). Then check:
   - the trial balance balances;
   - customer and supplier balances match the old ledger's ageing;
   - the inventory account equals the stock valuation (**Reconciliations**).
4. Run `manage.py verify_integrity` and take a backup. That backup is the go-live point.
5. **Saturday morning:** each branch opens its registers with the counted float and makes a test sale and refund.

If the totals do not agree and cannot be fixed by Saturday 07:00, stay on the old
system for another week: restore the empty database and repeat.
