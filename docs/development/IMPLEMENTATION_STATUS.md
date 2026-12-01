# Implementation status

Last updated: 1 December 2026 (Phase 4)

Legend: **Implemented** = code exists and its tests pass. **Planned** = not started.

## Phases

| Phase | Name | Status |
|---|---|---|
| 0 | Repository and engineering foundation | **Implemented, awaiting owner approval** |
| 1 | Identity, organization and access control | **Implemented, awaiting owner approval** |
| 2 | Product catalogue, units and pricing | **Implemented, awaiting owner approval** |
| 3 | Inventory, suppliers and procurement | **Implemented, awaiting owner approval** |
| 4 | Sales foundation and physical POS | **Implemented, awaiting owner approval and the supervised hardware test** |
| 5 | E-commerce storefront and online checkout | Planned |
| 6 | Order fulfilment and delivery | Planned |
| 7 | Accounting and financial control | Planned |
| 8 | Customer accounts, CRM and credit | Planned |
| 9 | Returns, warranty, HR and analytics | Planned |
| 10 | Production readiness and launch | Planned |

## Phase 4 checklist

| # | Task | Status | Where |
|---|---|---|---|
| 1 | Sales order and line domain | Done | `apps/sales/models.py` (`Sale`, `SaleLine` with price snapshot, stock allocations and issue cost, `SalePayment`) |
| 2 | Customer selection and walk-in policy | Done | Customer account (its price type) or walk-in at retail with an optional name and phone; till customer picker |
| 3 | Centralized pricing and discount authorization | Done | `apps/sales/services.py` (`quote`, `checkout`) price through `resolve_price`; `expected_total` check (409 `price_changed`); discounts need `sales.discount` or a manager approval (`apps/pos/approvals.py`, `/api/v1/pos/approvals/`) |
| 4 | Registers and register sessions | Done | `apps/pos`; `/api/v1/registers/`, `/api/v1/register-sessions/` (open, current, close, cash, report) |
| 5 | Cart and barcode lookup | Done | `/pos` scan field (barcode, SKU or name, keyboard-wedge scanners); `src/lib/cart.ts`; `POST /api/v1/sales/quote/` |
| 6 | Checkout and payment allocation | Done | `POST /api/v1/sales/checkout/`: cash with change, card and bank transfer with references, split payments that must add up |
| 7 | Receipt and invoice numbering | Done | `INV-<branch>-000001`, `RET-<branch>-…`, `SES-…` from the locked counter |
| 8 | Receipt rendering and print | Done | `/pos/receipts/[id]`, `/pos/return-receipts/[id]` (80 mm print layout, browser print) |
| 9 | Suspended and resumed sales | Done | `suspend`, `suspended`, `void` actions; resume completes the same sale |
| 10 | Cash movements and register close with reconciliation | Done | Paid in and out with reasons; close stores expected, counted and difference; `/pos/sessions/[id]` and `/erp/registers/sessions/[id]` |
| 11 | POS returns and refunds foundation | Done | `/api/v1/sale-returns/` (proportional refund, into quarantine at issue cost, cash in drawer check; disposition to stock or damaged) |
| 12 | Cashier and manager screens | Done | `/pos`; `/erp/sales`, `/erp/sales/[id]`, `/erp/registers`, `/erp/sale-returns` |
| 13 | Hardware test: barcode scanner and receipt printer | **Pending the owner** | The software side is tested in the browser (scan field with Enter, print layout and print call). A supervised test with the shop's chosen scanner and printer has not been done |

### Phase 4 acceptance criteria

| Criterion | Evidence |
|---|---|
| A cashier can open a register, scan, sell, take payment and print a receipt | Browser test "gate: open a register, scan, sell, take payment, print, refund and close" (`frontend/e2e/pos.spec.ts`); `test_cashier_sells_and_stock_is_issued_once` |
| A sale posts its stock issue exactly once | `test_cashier_sells_and_stock_is_issued_once`, `test_duplicate_checkout_returns_the_same_sale`, `apps/sales/tests/test_concurrent_checkout.py` (parallel checkouts on real PostgreSQL threads); `reconcile()` is clean afterwards |
| Split payments sum to the amount due | `test_split_payments_must_add_up`; database checks on `sales_sale` and `sales_salepayment` |
| Closing a register reconciles expected and counted cash | `test_register_close_reconciles_expected_and_counted_cash`, `test_another_cashier_cannot_close_a_session_but_a_manager_can`; the browser test closes 1.00 short and sees the difference |
| Discounts, voids and refunds require permissions | `test_discount_needs_permission_or_a_managers_approval` (including a reused or stolen token), `test_suspend_resume_and_void`, `test_refunds_need_permission_and_never_exceed_the_sale`; the browser test gets a manager's approval for a discount and a refund |
| Duplicate checkout requests do not create duplicate sales | `test_duplicate_checkout_returns_the_same_sale`, `test_the_same_checkout_sent_twice_at_once_makes_one_sale`, and the unique index on (`organization`, `idempotency_key`) |
| Gate: supervised end-to-end test with the selected POS hardware | **Not done.** Needs the owner with the chosen scanner and printer. See "Hardware test" below |

New permission keys: `sales.view` (Cashier, Salesperson, Accountant) and `pos.manage` (Branch Manager, through the POS module). `seed_access` adds them to the existing default roles once.

### Hardware test (for the owner)

1. Plug the scanner in as a USB keyboard (most do this out of the box) and set it to send Enter after each code.
2. Install the receipt printer's driver so it shows in the computer's printer list, with 80 mm paper.
3. Sign in as a cashier, open a register at `/pos`, and scan three different products. Each scan should add the item once.
4. Take a cash payment, press **Print receipt**, then **Print**, and choose the receipt printer. Check the receipt is readable, fits the paper width and shows the invoice number and total.
5. Do a refund and print the refund receipt, then close the register.
6. Note the scanner and printer models and anything that did not work.

## Phase 3 checklist

| # | Task | Status | Where |
|---|---|---|---|
| 1 | Stock locations and balances | Done | `apps/inventory/models.py` (`StockBalance` per location, item and lot: on hand, reserved, quarantine, damaged); `/api/v1/stock-balances/`, `/api/v1/stock-levels/` |
| 2 | Immutable movement ledger | Done | `StockMovement` + trigger in `apps/inventory/migrations/0002_immutable_stock_movements.py`; `/api/v1/stock-movements/` |
| 3 | Posting services | Done | `apps/inventory/services.py` (`post_movements`, `reverse_movement`, `reconcile`); `check_stock_ledger` command |
| 4 | Reservations | Done | `reserve()` / `release()`; `/api/v1/stock-reservations/` |
| 5 | Transfers with approval, dispatch and partial receipt | Done | `apps/inventory/documents.py`; `/api/v1/stock-transfers/` (approve, dispatch, receive, cancel, destinations) |
| 6 | Adjustments with reasons and approval | Done | `/api/v1/stock-adjustments/` (submit, approve, reject; creator cannot approve) |
| 7 | Stocktakes | Done | `/api/v1/stocktakes/` (snapshot, counts, post differences) |
| 8 | Batch and serial tracking | Done | `Product.tracking`; `Lot`, `SerialNumber`; `/api/v1/lots/`, `/api/v1/serial-numbers/`; tracking and base unit fixed once stock moves |
| 9 | Weighted average costing and valuation | Done | `VariantCost`; `/api/v1/stock-valuation/` (with CSV) |
| 10 | Suppliers and supplier contacts | Done | Supplier profile fields; `/api/v1/supplier-contacts/` |
| 11 | Purchase requests and approvals | Done | `apps/purchasing`; `/api/v1/purchase-requests/` (submit, approve, reject, convert to order) |
| 12 | Purchase orders | Done | `/api/v1/purchase-orders/` (approval limit, cancel, close short); `/api/v1/purchasing-policy/` |
| 13 | Goods receipts with partial receipts | Done | `POST /api/v1/purchase-orders/{id}/receive/`, `/api/v1/goods-receipts/` (rejects, freight, lots, serials) |
| 14 | Supplier invoice matching | Done | `/api/v1/supplier-invoices/` (three-way match, price tolerance, duplicate bill check, accept by another person) |
| 15 | Supplier returns | Done | `/api/v1/supplier-returns/` (at average cost) |
| 16 | Warehouse and procurement screens | Done | `/erp/stock`, `/erp/stock/movements`, `/erp/stock/valuation`, `/erp/transfers`, `/erp/adjustments`, `/erp/stocktakes`, `/erp/purchase-requests`, `/erp/purchase-orders`, `/erp/supplier-invoices`, `/erp/supplier-returns`, `/erp/suppliers/[id]` |
| 17 | Low-stock and movement reports | Done | Low-stock filter and reorder levels on `/erp/stock`; movement report with filters; CSV exports need `reports.export` and are audited |

### Phase 3 acceptance criteria

| Criterion | Evidence |
|---|---|
| Every stock change is an auditable movement | `test_every_change_is_a_movement_and_balances_reconcile`; every document action writes an audit event with the request ID |
| Posted movements cannot be edited or deleted | `test_posted_movements_cannot_be_changed_or_deleted` (ORM), `test_database_refuses_raw_updates_and_deletes` (raw SQL hits the trigger) |
| Balances reconcile to movements | `reconcile()` and `check_stock_ledger`; `test_reconcile_reports_a_tampered_balance`; the seeded stack and the browser-test data reconcile |
| Concurrent operations do not oversell; negative stock blocked | `apps/inventory/tests/test_concurrency.py`: parallel issues and reservations on real PostgreSQL threads; `test_balance_constraints_block_negative_stock_in_the_database` |
| Partial receipts and transfers work | `test_gate_purchase_order_to_goods_receipt_to_stock`, transfer tests in `test_documents.py`; browser test "transfer with a partial receipt" |
| Valuation reproducible from stored data | `test_weighted_average_cost_and_reproducible_valuation`: valuation equals the sum of posted movement values and survives a rebuild |
| Gate: PO → GRN → stock balance | Backend test above, and browser test "gate: purchase order → goods receipt → stock balance" (buyer orders, warehouse receives 30 of 50 with 2 rejected, ledger shows +30 bags) |

New permission keys: `inventory.approve`, `inventory.reserve`, `inventory.stocktake`, `purchasing.view`, `purchasing.invoice`, `purchasing.return`. Migration `access/0003` also adds, once, `inventory.receive` to Branch Manager, `inventory.adjust` to Warehouse Supervisor, and `reports.view` / `reports.export` to Inventory Manager.

## Phase 2 checklist

| # | Task | Status | Where |
|---|---|---|---|
| 1 | Categories and hierarchy | Done | `apps/catalog/models.py`, `/api/v1/categories/` (paths, cycle check, archive) |
| 2 | Brands | Done | `/api/v1/brands/` |
| 3 | Products and variants | Done | `/api/v1/products/` (variants created with the product), `/api/v1/variants/` |
| 4 | SKU and barcode records | Done | SKU unique per organization ignoring case; barcode policy in `docs/database/DATABASE_CONSTRAINTS.md`; `/api/v1/barcodes/`, `/api/v1/variants/lookup/?code=` |
| 5 | Image and document metadata | Done | `/api/v1/product-media/` (https URLs; file uploads come with object storage) |
| 6 | Units of measure | Done | 13 default units per organization (`apps/catalog/defaults.py`), `/api/v1/units/` |
| 7 | Controlled unit conversions | Done | `apps/catalog/services.py`, `/api/v1/unit-conversions/` (no edits, deactivate and replace) |
| 8 | Supplier-product references | Done | `apps/suppliers`, `/api/v1/suppliers/`, `/api/v1/supplier-products/` |
| 9 | Specifications | Done | `/api/v1/product-specifications/` |
| 10 | Price lists and lines | Done | `apps/pricing`, `/api/v1/price-lists/`, `/api/v1/price-list-lines/` |
| 11 | Quantity breaks and validity periods | Done | `min_quantity` per line; `valid_from`/`valid_to` per list |
| 12 | Customer-group and customer-specific pricing | Done | `apps/customers`, `/api/v1/customers/`, `/api/v1/customer-groups/` |
| 13 | Centralized pricing service | Done | `apps/pricing/services.py` (`resolve_price`), `POST /api/v1/pricing/quote/` |
| 14 | Product CRUD, search, filters, import/export | Done | Search by name, Arabic name, SKU, brand or barcode; category filter includes subcategories; `/api/v1/products/import/`, `/api/v1/products/export/` |
| 15 | ERP catalogue screens | Done | `/erp/products`, `/erp/products/[id]`, `/erp/products/import`, `/erp/catalog`, `/erp/price-lists`, `/erp/price-check`, `/erp/customers`, `/erp/suppliers` |

### Phase 2 acceptance criteria

| Criterion | Evidence |
|---|---|
| SKU and barcode constraints work | Database and API tests in `apps/catalog/tests/test_catalog_api.py` (duplicates, case, other organization) |
| Required units and fractional quantities | `apps/catalog/tests/test_conversions.py`: per-unit decimal places, whole-number pack units, floats rejected |
| Conversion tests for representative materials | Tiles (box/m²), cement (bag/t), rebar (kg/pc/bundle/t), cable (m/roll), paint (l/gal), screws (pc/box), sand (m³/t), pipe (m/pc) |
| Deterministic pricing resolution | `apps/pricing/tests/test_resolve_price.py`: order of lists, branch beats organization, priority and code tie-breaks, quantity breaks, dates, promotions |
| Snapshots unaffected by later changes | `test_snapshot_is_unaffected_by_later_price_changes` changes the list price, the reference price and the pack size after the snapshot |
| Unauthorized overrides rejected and audited | Engine and API tests: 403 plus a `pricing.override_rejected` audit event with the request ID; discount permission is per branch; below-minimum needs `pricing.override_minimum` |

New permission keys: `products.view_cost`, `catalog.manage`, `pricing.view`, `pricing.manage`, `pricing.override_minimum`, `customers.view`, `customers.manage`, `suppliers.view`, `suppliers.manage`. `seed_access` adds a new key to the default roles that list it, once, when the key is first created; roles an administrator edited are not changed afterwards.

## Phase 1 checklist

| # | Task | Status | Where |
|---|---|---|---|
| 1 | Custom user model | Done | `apps/accounts/models.py` (organization, email unique case-insensitively, phone, language) |
| 2 | Organization | Done | `apps/organizations/models.py`, `GET/PATCH /api/v1/organization/` |
| 3 | Branches | Done | `/api/v1/branches/` |
| 4 | Warehouses and stock locations | Done | `/api/v1/warehouses/`, `/api/v1/stock-locations/` |
| 5 | Roles and granular permissions | Done | `apps/access/catalog.py`, `/api/v1/roles/`, `/api/v1/permissions/` |
| 6 | User-role assignments with scope | Done | `/api/v1/users/{id}/role-assignments/` (organization, branch or warehouse scope) |
| 7 | Branch and warehouse assignments | Done | Covered by scoped role assignments (ADR-0004) |
| 8 | Login, logout, session strategy, password reset | Done | `/api/v1/auth/*`: sessions with CSRF, rate limiting, email reset link |
| 9 | User administration screens | Done | `/erp/users`, `/erp/roles`, `/erp/branches`, `/erp/warehouses`, `/erp/audit`, `/erp/account`, `/login`, `/reset-password` |
| 10 | Audit event foundation | Done | `apps/audit`: append-only model + PostgreSQL trigger, `record_event()`, `/api/v1/audit-events/` |
| 11 | Scoping helpers and permission classes | Done | `apps/access/services.py`, `apps/access/permissions.py` |
| 12 | Seed command for roles and permissions | Done | `seed_access` (runs on every start), `seed_dev_data` (DEBUG only) |

### Phase 1 acceptance criteria

| Criterion | Evidence |
|---|---|
| Users only access assigned organization/branch/warehouse data | `tests/test_branch_isolation.py`, `apps/access/tests/test_services.py` |
| Backend denies unauthorized requests even when API IDs are changed | Out-of-scope IDs answer 404; other-organization IDs in request bodies answer 400; writes into another branch answer 403 (`tests/test_branch_isolation.py`) |
| Permission checks are tested | Allowed and denied paths for every endpoint group; anonymous and no-organization users denied |
| User and role changes are auditable | `user.*`, `role.*`, `role_assignment.*`, `auth.*`, `branch.*`, `warehouse.*` events with before/after changes and request ID |
| Super Admin and Business Owner configurable without frontend privilege assumptions | Both are ordinary editable roles; `is_staff`/`is_superuser` grant nothing; the UI only reads `/auth/me/` |

## Phase 0 checklist

All 12 tasks are done. See `docs/development/PHASE_0_PLAN.md`.

## Phase 4 verification log (1 December 2026, Linux, Docker 29)

- Backend `pytest`: 251 passed (21 new for Phase 4), against real PostgreSQL 16, including two concurrent checkout tests.
- `ruff check`, `ruff format --check`, `mypy`, `makemigrations --check`, OpenAPI schema validation: clean.
- Frontend `eslint`, `tsc --noEmit`: clean. `vitest`: 30 passed (8 new for money and cart helpers). `next build`: succeeded.
- The Phase 3 database migrated forward; `seed_dev_data` added the three registers.
- Playwright (`make e2e`): 12 browser tests passed, 1 of them new. The new test, as `doha.cashier`:
  - opens `DOH-1` with a float, scans the cement barcode twice and pays cash with 10.00 change;
  - opens the receipt and prints it (the print call is counted, no printer attached);
  - sells screws with a 10% discount, approved by `doha.manager` at the till;
  - refunds one bag of the first sale in cash, approved by `doha.manager`;
  - closes the register 1.00 short and sees the expected cash, the count and the difference;
  - sees the registers page without the "Add register" button; then `doha.manager` finds the invoice in the ERP.
- Manual pass at 390 px over the till (open, cart, close), sales, sale detail, registers, session report and customer returns: no browser console errors. The sale detail page scrolled sideways at 390 px; fixed, and the till got the same fix.
- No receipt printer or scanner was attached. The hardware gate is open.

## Phase 3 verification log (1 December 2026, Linux, Docker 29)

- Backend `pytest`: 230 passed (53 new for Phase 3), against real PostgreSQL 16, including the concurrency tests.
- `ruff check`, `ruff format --check`, `mypy`, `makemigrations --check`, OpenAPI schema validation: clean.
- Frontend `eslint`, `tsc --noEmit`: clean. `vitest`: 22 passed. `next build`: succeeded.
- The Phase 2 database migrated forward. `seed_dev_data` added the two new users and the sample opening stock, and `check_stock_ledger` reported that balances and costs agree with the ledger.
- Playwright (`make e2e`): 11 browser tests passed, 4 of them new. The new tests cover:
  - the gate: a buyer's purchase order, a partial goods receipt with rejects by the warehouse, and the movement in the ledger;
  - a transfer dispatched by one branch and partly received at another warehouse;
  - an adjustment that its creator cannot approve, approved by the inventory manager;
  - the low-stock report, and a cashier who sees stock but cannot create transfers or adjustments, including a direct API call answering 403.
- Manual pass as owner at 390 px over stock, movements, valuation, transfers, adjustments, stocktakes, purchase requests, purchase orders, supplier invoices and supplier returns: no browser console errors and no horizontal page scrolling (wide tables scroll inside their card).

## Phase 2 verification log (30 November 2026, Linux, Docker 29)

- Backend `pytest`: 177 passed (99 new for Phase 2), against real PostgreSQL 16.
- `ruff check`, `ruff format --check`, `mypy`, `makemigrations --check`, OpenAPI schema validation: clean.
- Frontend `eslint`, `tsc --noEmit`: clean. `vitest`: 18 passed. `next build`: succeeded.
- The Phase 1 database migrated forward on `make up`. `seed_access` added the 9 new permission keys to the existing default roles, and `make seed` loaded the sample catalogue, customers and price lists.
- Playwright: 7 browser tests passed, 3 of them new. The new tests cover:
  - the owner creating a product, adding a box unit and getting a per-box price;
  - a contractor getting the group's quantity-break price;
  - a cashier being refused a manual price, and refused a product write when calling the API directly;
  - an import with errors that saves nothing.
- Manual pass as owner on desktop and at 390 px over products, product detail, catalogue setup, import, price lists, price-list detail, price check, customers and suppliers. There were no browser console errors and no horizontal scrolling.
  - This pass found that Next.js 16.4's development-only "instant navigation" check logged an error on every ERP page, including the Phase 1 pages; the Phase 1 log missed it. It is now limited to pages that opt in (`next.config.ts`).
- All five Compose services were healthy. `make smoke` passed.

## Phase 1 verification log (30 November 2026, Linux, Docker 29)

- Backend `pytest`: 78 passed (real PostgreSQL 16; locmem cache for throttling).
- `ruff check`, `ruff format --check`, `mypy`, `makemigrations --check`, OpenAPI schema validation: clean.
- Frontend `eslint`, `tsc --noEmit`: clean. `vitest`: 13 passed. `next build`: succeeded.
- Playwright: 4 browser tests passed against the Docker Compose stack after `make seed`. They cover a wrong password, the owner seeing everything, a branch manager limited to one branch (including direct API calls answering 403), and sign-out.
- Manual click-through as owner: created a branch, a user and a branch-scoped Cashier assignment, edited a role, viewed locations and the audit log, and changed a password. There were no browser console errors and no horizontal scrolling at 390 px width.
- All five Compose services were healthy. `make smoke` passed.

## Known limitations

- Arabic/RTL interface is not built yet. Arabic names are stored and shown right-to-left in tables.
- Product images and documents are stored as https links. File uploads need object storage (Phase 10 configuration).
- Price snapshots are stored on sale lines. Quotations (Phase 8) will store them too.
- Customer credit (sale on account) is not built yet (Phase 8). The till takes cash, card and bank transfer.
- Sales, payments and returns are not posted to accounts yet (Phase 7).
- Receipts print through the browser. There is no direct ESC/POS printing or cash-drawer opening yet, and the supervised hardware test is pending.
- Line discounts on a suspended sale are entered again when it is resumed.
- A completed sale cannot be voided; it is corrected with a return.
- Card payments are recorded with the terminal's approval code. There is no card terminal integration.
- Tax is not modelled (Qatar has no VAT today).
- Changing a product's base unit is blocked once it has conversions or prices, and (with tracking) once it has stock movements.
- Movements are valued when posted. A back-dated receipt does not revalue later issues.
- Stock in transit is shown on stock levels but not included in valuation.
- Supplier invoices are matched but not yet posted to accounts payable (Phase 7).
- `make e2e` clears the login rate limiter between test files, because the tests sign in more often than the limit allows.
- Branch-scoped users cannot yet manage staff in their own branch. User and role administration needs an organization-wide grant.
- Playwright tests are not in CI yet (they need the full stack).
- No account lockout beyond rate limiting (10 login attempts per minute per client IP).
- Password-reset email uses the console backend until an email provider is configured.
- `docker-compose.prod.yml`, Nginx and production deployment docs are Phase 10 work.
- Django's own post-response 4xx log lines show `request_id` as `-`.
