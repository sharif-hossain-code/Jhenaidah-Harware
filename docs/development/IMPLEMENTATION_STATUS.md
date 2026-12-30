# Implementation status

Last updated: 31 December 2026 (Phase 10 in progress: everything that can be prepared before a production server exists is done)

Legend: **Implemented** = code exists and its tests pass. **Planned** = not started.

## Phases

| Phase | Name | Status |
|---|---|---|
| 0 | Repository and engineering foundation | **Implemented, awaiting owner approval** |
| 1 | Identity, organization and access control | **Implemented, awaiting owner approval** |
| 2 | Product catalogue, units and pricing | **Implemented, awaiting owner approval** |
| 3 | Inventory, suppliers and procurement | **Implemented, awaiting owner approval** |
| 4 | Sales foundation and physical POS | **Implemented, awaiting owner approval and the supervised hardware test** (hardware test on hold at the owner's request) |
| 5 | E-commerce storefront and online checkout | **Implemented, awaiting owner approval** (sandbox payments only; no real gateway chosen yet) |
| 6 | Order fulfilment and delivery | **Implemented, awaiting owner approval** (delivery charges now post to their own income account, Phase 7) |
| 7 | Accounting and financial control | **Implemented, awaiting owner approval and the accountant's validation** (the gate: an accountant must validate the scenarios in `docs/accounting/ACCOUNTING_POLICY.md` before production use) |
| 8 | Customer accounts, CRM and credit | **Implemented, awaiting owner approval** (the gate: the owner validates the retail, wholesale and contractor scenarios) |
| 9 | Returns, warranty, HR and analytics | **Implemented, awaiting owner approval** (the gate: business users validate the after-sales and management reporting scenarios) |
| 10 | Production readiness and launch | **Prepared, awaiting the owner's decisions and UAT** (production server, domain, email and payment provider, then UAT and the go-live approval) |

## Phase 10 checklist

| # | Task | Status | Where |
|---|---|---|---|
| 1 | Security review and threat model | Done | `docs/operations/SECURITY_REVIEW.md`: assets, attackers, STRIDE controls with their tests, findings (none critical open) and remaining risks |
| 2 | Review all role and data-scope permissions | Done (automated) | `apps/access/tests/test_permission_review.py` checks every API endpoint (public by review, or sign-in plus a mapped catalogue key), refuses anonymous and role-less users on every staff list, and keeps `docs/operations/PERMISSIONS_MATRIX.md` current |
| 3 | Performance tests on key workflows | Done in development | `tests/test_query_counts.py` (no per-row queries on busy lists and reports; four fixed); `scripts/perf/load_test.py`; results in `docs/operations/PERFORMANCE.md`. Repeat on the staging server |
| 4 | Test POS devices in the operating environment | **On hold** | At the owner's request (Phase 4 hardware test); UAT scenario 24 |
| 5 | Test payment provider production configuration | **Waiting for the owner** | No real provider is chosen; the sandbox is off in production and refuses to start without its secret |
| 6 | Test database backup and restore | Done (drill in development) | `scripts/backup.sh`, `scripts/restore.sh check\|replace`, `verify_integrity`; drill log in `docs/operations/BACKUP_AND_RECOVERY.md`. Repeat on production after go-live |
| 7 | Configure production secrets and storage | Done (configuration) | `deploy/env.production.example`, `.env.production` (root-only, never committed); production settings refuse unsafe values; volumes for data, private files and backups |
| 8 | HTTPS, domain, reverse proxy and security headers | Done (configuration); domain waits for the owner | `docker-compose.prod.yml`, `deploy/Caddyfile` (validated), `frontend/src/lib/security-headers.ts`; `check --deploy` passes |
| 9 | Monitoring, error reporting and alerts | Done (configuration) | `ops_check` (`--alert`), `/api/v1/health/ops/` (token), worker heartbeat, optional Sentry with scrubbing; `docs/operations/MONITORING_AND_INCIDENTS.md` |
| 10 | Scheduled jobs and task retry policies | Done | Beat schedule (reminders at 08:00 Qatar time, heartbeat), email retries with backoff, worker limits; host cron for backups, checks and integrity in `DEPLOYMENT.md` |
| 11 | Data import and migration plan | Done | `create_organization`, `import_data customers\|suppliers\|opening-stock` (check first, all or nothing, audited), templates; `docs/operations/DATA_MIGRATION_PLAN.md` |
| 12 | User training and operating procedures | Done | `docs/operations/USER_TRAINING_GUIDE.md` (by role), runbooks |
| 13 | User acceptance testing | **Plan ready; needs the business** | `docs/operations/UAT_PLAN.md` (24 scenarios, defect log, attendance, sign-off). Automated: `tests/test_business_scenario.py` (section 14) and the browser suite against a production build |
| 14 | Rollback and incident response plans | Done (rollback by restore drilled; redeploy rollback to rehearse on staging) | `MONITORING_AND_INCIDENTS.md` |
| 15 | Deploy using a documented release checklist | Checklist ready; **no production server yet** | `docs/operations/RELEASE_CHECKLIST.md`, `DEPLOYMENT.md` |
| 16 | Monitor initial launch and resolve critical issues | Not started (after go-live) | |

### Phase 10 acceptance criteria

| Criterion | Evidence |
|---|---|
| Production environment uses managed secrets and secure configuration | Secrets only from `.env.production`; start-up refuses a weak key, missing hosts or an unprotected sandbox; `check --deploy` passes (`apps/core/tests/test_operations.py`). **Pending:** the real server |
| Backup restore has been demonstrated, not merely configured | Drill on 2 December 2026: backup, restore check into a scratch database (integrity and counts verified), full replace into a throwaway database, damaged backup refused. **Pending:** the same on production |
| Critical workflows pass UAT | Automated equivalents pass (backend suite, section 14 scenario, 25 browser tests against a production build). **Pending:** UAT by the business |
| No unresolved critical security or data-integrity defects remain | None open (SECURITY_REVIEW.md); one high defect found and fixed (receiving without freight) |
| Monitoring and alerting are active | Built and tested (`ops_check`, ops endpoint, heartbeat, Sentry scrubbing). **Pending:** switching them on for the production server |
| Rollback procedure is documented and tested where feasible | Documented; restore-based rollback drilled; redeploy rollback to rehearse on staging (UAT scenario 22) |

**Gate:** explicit go-live approval from the business owner (UAT_PLAN.md, sign-off).

## Changes requested after Phase 9

| Change | Status | Evidence |
|---|---|---|
| Till receipt in the owner's chosen layout (December 2026): bilingual header with the company's Arabic name, branch email and Arabic address; payment method in English and Arabic; one block per item with its barcode, unit, original price, quantity, net price and total; totals with the amount in words; total item quantity; a Code 128 barcode of the invoice number; a per-branch footer in English and Arabic (set under **Branches**) | Done, awaiting review | `apps/sales/tests/test_receipt.py`, `frontend/src/lib/receipt.test.ts` (barcode checked symbol for symbol against ReportLab), `e2e/pos.spec.ts` |
| Till hardening after a design critique (December 2026, frontend only; no API or business-rule change): a barcode scan that lands in the quantity, discount or customer field goes to the cart and the field keeps its value, and typing with a button or unit selected goes to the scan field (serial-number fields still take scans); each scan is confirmed with a status line and the line is brought into view; quantities of 1,000 or more get a "check it" warning that does not block the sale; one unfinished line no longer blanks the other lines' prices, and the total shows "—" with "Fix the line marked in red" instead of 0.00; Escape closes only the top dialog (the manager approval no longer closes Payment and loses the payments), and focus returns to the scan field when a dialog closes | Done, awaiting review | `frontend/src/lib/scanner.test.ts`, `frontend/src/lib/cart.test.ts`, new browser test in `e2e/pos.spec.ts` (written, not yet run: see the change's notes); checked by hand on the running stack |
| Till polish after the same critique (December 2026, frontend only; no API or business-rule change) | Done | Payment: when the amount typed covers what is due, Complete sale (or Enter) takes it as the last payment, so exact cash is one tap; quick cash buttons (exact amount and the next round sums, `cashSuggestions` in `src/lib/money.ts`); switching to card or transfer drops cash over-tender; focus starts on the amount. Cart: two-row lines with the line total on the right, 48px steppers and fields, SVG icons instead of text glyphs, thousands separators (`groupDigits`), the discount row only when there is a discount, "Updating prices…" while the quote runs, "Tap again to clear" for carts of three lines or more, the approval badge reads "Manager approval at payment". Sale complete shows the change due as the headline. Customer search results float over the page so Pay does not move; walk-in name and phone sit behind a link. The POS header renders while the account loads and has no eyebrow label; Close register is set apart in red. Dialogs keep Tab inside and focus a chosen field; form hints and errors are tied to their fields (`aria-describedby`, `aria-invalid`); placeholders use the muted colour. Checks: `npm run lint`, `npm run typecheck`, `npm test` (92 passed) in the frontend container; checked by hand at 1280×800 and 1024×768 without completing a sale. Still open from the critique: Arabic/right-to-left till layout, keyboard shortcuts, quick-pick items and on-screen help. The Playwright suite was not run (no browsers installed). |
| Shop redesign ("The Yard"), search suggestions, ERP navigation and a performance pass (December 2026, frontend only; no API or business-rule change) | Done, awaiting review | **Shop:** each top-level category is a lettered bay (A, B, C…, no I or O; sub-categories share their bay's letter; `src/lib/yard.ts`) shown as navy plates with a gold edge on the home page, with up to three newest products and their prices; products are square shelf tags with a three-bar stock gauge; the home page opens on a large search field; listing pages get a navy header plate; product pages without a photo show the bay plate instead of an invented picture; online orders show their progress as a line of stops (`loadLine`). Arabic headings keep normal letter spacing. **Search suggestions** (`src/components/store/search-box.tsx`, `src/lib/suggest.ts`): matching categories with product counts and products with price, unit, stock and a thumbnail (or bay letter), after 2 characters and a 150 ms pause; recent searches (last 5, kept in the browser, with Clear) when the field is empty; Arabic matching ignores diacritics and alef/ta-marbuta variants; full combobox keyboard support; the header field keeps the query on the results page; the highlighted suggestion's page is prefetched. **ERP:** sidebar grouped into Catalogue, Selling, Online store, Delivery, Stock, Purchasing, People, Finance and Administration, with a "Go to" filter (Enter opens the first match) and one fold-out menu on phones; cards use a hairline edge, tables use tabular figures and row hover, buttons give press feedback. **Performance:** the Arabic font is no longer preloaded on every page (it still loads when Arabic text appears); the product photo is fetched first; the home page keeps its height while loading (blank plates, blank tags and a reserved footer contact block), so nothing jumps when data arrives. **Design review:** an independent finish review of the home page and suggestion panel asked for six fixes (suggestions use the same stock gauge as the tags, no fake hang-hole on tags, gold kept for the cart and kick-plates, readable top-seller names, the odd last bay spans the row on phones, a palette focus ring on the search field); all six were scored resolved and the review ended in "ship". The ERP screens, the other shop pages and Arabic were checked by hand but not part of that review. `DESIGN.md` at the root (with `.impeccable/design.json`) now documents the shop's design system. Checks: `npm run lint`, `npm run typecheck`, `npm test` (107 passed) in the frontend container; checked by hand at 1440×900 and 375×812 in English and Arabic. Not done: a page-by-page pass over the ERP screens beyond the shared shell and UI kit; the Playwright suite was not run. |
| UI and UX follow-ups from the design-engineering review (December 2026, frontend only; no API or business-rule change) | Done, awaiting review | **ERP lists keep their state in the address bar** (`src/lib/url-state.ts`): filters, search and page number survive a reload, going back from a record and a shared link on every paged list (sales, online orders, deliveries, stock and movements, products, customers, suppliers, users, employees, leave, returns, sale returns, warranty, pick lists, supplier invoices, registers, audit, journals, payments, expenses, accounting events, price-list lines and the shared document lists). Defaults are left out of the URL; "All" on a list whose default is a filter is kept as `?status=`; search fields update the URL 300 ms after the last key; several changes in one click (filter plus back to page 1) make one history replace. A page number past the end (an old link, or records removed since) no longer shows "Invalid page.": the list loads page 1 to learn the count and moves to the last page (`usePageInRange` in `src/components/erp/pager.tsx`). **Lists keep the old rows, dimmed, while the next page or filter loads** (`placeholderData: keepPreviousData`, `Table stale`), instead of flashing "Loading…". **Shop:** the add-to-cart button reads "Adding…", then "Added" with a check for 1.5 s; the confirmation line has reserved space so the page does not jump; the cart count gives a 200 ms bump when it rises (not under reduced motion); removing a cart line leaves "Removed: … · Undo" in its place for 5 s; the cart dims while saving; the checkout summary keeps the last quote, dimmed, when the delivery zone or pickup changes, and the order cannot be placed until the new quote arrives (`aria-live` now on the total only). Bay plates lift only on devices with a real hover (200 ms, was 320 ms); product tiles 200 ms. Checks: `npm run lint`, `npm run typecheck`, `npm test` (115 passed, 4 new for `nextQuery`, 4 for `usePageInRange`) in the frontend container; checked in the browser: employees "All" filter sticks, movements filter restored from the URL and old rows dimmed while loading, add-to-cart labels and badge bump, form height unchanged, cart remove and undo, an out-of-range movements link lands on the list. Not done: Playwright suite not run; Arabic not rechecked for these changes. |
| Shop search, filtering and display, from desk research (December 2026; shop API and frontend; no change to prices, stock or permissions) | Done, awaiting review | **Research:** `docs/research/shop-search-and-browse-2026-12.md` synthesises Baymard Institute's published findings and leading hardware and trade sites (Home Depot, Grainger, Lowe's, McMaster-Carr, ACE UAE) against our shop. It is secondary research: no interviews or analytics from our own customers. **Search (backend, `apps/shop/search.py`):** every word must match somewhere (name, Arabic name, description, brand) in any order, or the whole query is an exact SKU or barcode; when nothing matches, unknown words are corrected to the closest word in the store's own catalogue (`difflib`, no new infrastructure) and the response says so (`corrected_query`); relevance ranks names that start with the query, then whole-word matches. **Filters (backend):** several brands (`brand=A\|B`), `min_price`/`max_price` on the server-priced unit price (invalid bounds ignored), and facets for categories (with counts, top 12) and the price range. OpenAPI regenerated. **Results page:** brand checkboxes with counts, a price range (applied with a button), a category facet with counts on searches, removable chips for every filter in use with "Clear filters", a "Filters (n)" button that opens the panel on phones with "Show N products", the current shelf kept on screen (dimmed) while a filter loads, and "Nothing matched … Showing results for …" when a query was corrected. **Suggestions:** "Did you mean …?" for typos; "in <category>" scope rows under "See all results"; the part of a suggestion the shopper has not typed is bold (not the typed part); a highlighted recent search is copied into the field for editing; the page behind the panel dims on larger screens. **Recently viewed:** up to 8 products remembered in this browser (slug, name, image; never a price) and shown on product pages and the home page. Checks: backend `ruff check`, `ruff format --check`, `mypy` on the changed files, `pytest apps/shop` (26 passed, 6 new; 2 failures in `test_orders.py` on an empty mail outbox also fail on the committed code, so they predate this change); frontend `npm run lint`, `npm run typecheck`, `npm test` (119 passed, 4 new for recently viewed); checked in the browser at 1440×900 and 375×812: typo correction, multi-brand, price range, chips, phone filter panel, suggestion panel with "did you mean" and scope rows, recently viewed. Not done: Arabic not rechecked; Playwright not run; the full `make backend-check` not run; "buy again", quick order by SKU, saved lists, specification filters and delivery dates are recommended in the research but need owner approval as scope. |
| "Buy again" and quick order by SKU for returning trade buyers (December 2026; shop API and frontend; approved as scope by the owner on 9 December 2026; no migration, no new permission keys, no change to prices, stock or checkout) | Done, awaiting review | **Buy again** (`GET /api/v1/shop/buy-again/`, `apps/shop/selectors.py`): signed-in shop accounts only (403 `not_signed_in` otherwise). It lists the items (variant and unit) from the account's own paid online orders (confirmed or completed; unpaid, cancelled and expired orders do not count), newest first, with the last quantity, last order date and how many orders included it. Prices are today's prices for that account through the same `price_cart` engine as the cart, so business pricing applies; stock is the public label only; items no longer sold online are left out; at most 30. Shown as a "Buy again" section on the account page (quantity to change, Add per item, "Add all in stock") and as a home-page row of up to 8 for signed-in shoppers. **Quick order** (`POST /api/v1/shop/quick-order/check/`, page `/{lang}/quick-order`, linked from the header, footer and account page): open to guests like search and the cart, rate-limited (`THROTTLE_QUICK_ORDER`, default 30/min), at most 100 lines. The buyer types or pastes one line per item: SKU or barcode, quantity (1 if left out) and an optional unit code. Spaces, tabs, commas and semicolons separate; Arabic digits are read as Western digits. The server matches SKUs in any case and barcodes (a box barcode picks the box), and reports per line: unknown code, not sold online (nothing else about the item), unit not sold (with the units it comes in), invalid quantity (zero, too large, or more decimals than the unit allows), no price; not enough stock is a warning and the line can still be added. "Add N to cart" adds only the ready lines; the lines that need fixing go back into the box. Neither endpoint changes the cart: the browser adds lines through `PUT /shop/cart/`, and checkout prices everything again. **Fix found during the browser check:** cart lines (and the new lists) returned quantities such as 200 as `2E+2` (`Decimal.normalize()`), so the browser treated them as invalid; quantities are now plain decimals. OpenAPI regenerated. Checks: backend `ruff check`, `ruff format --check`, `mypy`, full `pytest` in the backend container (337 passed, 5 failed; the same 5 fail on the committed code without this change: four find an empty mail outbox in `apps/shop/tests/test_orders.py` and `apps/delivery/tests/test_delivery.py`, and `test_schema_requires_staff_outside_development` gets 200, so they come from the container's settings, not from this change); `apps/shop/tests/test_trade.py` adds 7 tests (guests denied buy again, another account's orders never shown, unpaid orders left out, today's business price used, items no longer online dropped, SKU in any case and box barcode, each bad line reported, business price in quick order, bad requests refused). Frontend `npm run lint`, `npm run typecheck`, `npm test` (124 passed, 5 new in `src/lib/quick-order.test.ts`). Checked in the browser at 1024×768 in English and Arabic, against a test account with a sandbox-paid order: quick order as a guest (good and bad lines, add the ready ones), the account page's buy again and "Add all in stock", the home-page row, and Arabic quick order with Arabic digits; quick order results at 375×812 (no sideways scrolling). Not done: Playwright not run; saved lists and delivery dates (research theme 5) are not part of this change. |
| Recommended products on the online store (December 2026; shop API and frontend; requested by the owner on 11 December 2026; no migration, no new permission keys, no new infrastructure, no change to prices, stock or checkout) | Done, awaiting review | **Backend** (`apps/shop/recommendations.py`): "Often bought together" counts the distinct baskets in the last 365 days (paid online orders, confirmed or completed, and completed till sales; unpaid orders and voided sales do not count; at most 500 baskets per product) that contain the product, and ranks the other products by how many of those baskets include them. "Similar" fills the rest from the same category, then sibling categories under the same parent, then the same brand. Only products sold online, with a price, are returned; a product is never recommended twice or alongside itself; in-stock products come first among the similar ones. Cards carry the public shelf price and stock label only, never basket details. **Endpoints:** `GET /api/v1/shop/products/{slug}/recommendations/` (404 for unknown or offline products) and `GET /api/v1/shop/recommendations/?products=a,b` for the cart (at most 20 slugs; the cart products themselves are left out). Both public, like the product page. OpenAPI regenerated. **Frontend** (`components/store/recommended.tsx`): the product page shows "Often bought together" and "You may also like"; the cart shows "Recommended for your order"; English and Arabic. Checks: `ruff check`, `ruff format --check`, `mypy`, schema validation with no warnings, full backend `pytest` (346 passed, 4 new in `apps/shop/tests/test_recommendations.py`); frontend `npm run lint`, `npm run typecheck`, `npm test` (124 passed). Checked in the browser on the seeded dev data at 1280 wide in English and 390 wide in Arabic. Not done: Playwright not run; no new frontend unit tests. |
| Staff guide and shop test guide (December 2026; documentation only; requested by the owner on 11 December 2026; no code change) | Done, awaiting review | `docs/guides/ERP_STAFF_GUIDE.md`: a playbook for every internal role (sign-in, navigation, scopes and the 12 standard roles, the rules that apply everywhere, a quick start per role) and how-tos for each module: catalogue and pricing, the till, quotations to invoices, customers and credit, returns, warranty, online orders and store settings, picking and delivery (including drivers), stock, purchasing, HR and payroll records, accounting, reports, administration, an approvals table, troubleshooting and a glossary of document numbers. `docs/guides/ECOMMERCE_TEST_GUIDE.md`: for the testing team; environments and accounts (no passwords), the seeded catalogue, zones and weights, 14 rules the shop must enforce, 105 test cases with expected results (navigation and RTL, search, filters, product, cart, checkout and fees, sandbox payment, tracking, accounts, buy again and quick order, recommendations, the staff side, store settings, security, accessibility, SEO), a 15-minute smoke test, the automated suites, a defect template with severity levels, and known limits. Checked against the code and the running development stack: seeded users, catalogue, units and prices, zones, store settings, order status labels, button labels, robots.txt; in the browser, quick order (ready lines, unknown code, whole-number unit, wrong unit, lower-case SKU with a semicolon) and tracking with a wrong email; by API, typo correction, word order, SKU search, guest denial of buy again and the staff API. **Found while checking:** in development the sitemap lists `http://localhost:3000` addresses while the app runs on 3010 (`FRONTEND_URL`); noted in the test guide (SEO-02). Not done: the guides have not been read by staff or testers yet, and screenshots are not included. |
| Till sales and refunds with a long branch code (31 December 2026; found on the test server; two migrations, no data change) | Done, awaiting review | A branch code may have 20 characters, but the number sequence allowed 10 for `INV-<branch code>`, so codes over 6 characters made checkout fail with HTTP 500. `DocumentSequence.prefix` is now 30 and `StockMovement.document_number` is 40, like the sale number. `test_long_branch_codes_can_sell_and_refund` sells and refunds with a 9 and a 20 character code. |

## Phase 9 checklist

| # | Task | Status | Where |
|---|---|---|---|
| 1 | Return authorisation and inspection | Done (online orders; till returns and credit notes from earlier phases) | `ReturnRequest` (`RMA-`): ask (`sales.create`), authorise or reject with a reason (`sales.refund`), receive (`inventory.receive`), inspect each line (`inventory.approve`); `/api/v1/return-requests/`, `/erp/returns`, "Start a return" on the online order; ADR-0013 |
| 2 | Restock, quarantine and damage dispositions | Done | Returned goods (online returns, credit notes, till returns) go into quarantine at their issue cost; inspection moves them to on-hand or damaged |
| 3 | Refunds, exchanges and credit notes | Done | Online: refund through the provider for the value received, never more than is left of the payment, retried if refused; trade: credit notes; till: refunds. Exchanges are a return plus a new sale (ADR-0013) |
| 4 | Warranty policies and claim intake | Done | `WarrantyPolicy` (never edited), dated `WarrantyAssignment` per product or category (`warranty.policy`, organization-wide); coverage lookup by sale number; `WarrantyClaim` (`WAR-`) from a till sale, online order or trade invoice (`warranty.claim`); `/api/v1/warranty-policies/`, `/api/v1/warranty-claims/`, `/erp/warranty`, `/erp/warranty/policies`; ADR-0014 |
| 5 | Repair, replacement and rejection workflows | Done | Inspect with a note, decide repair, replace or reject with a reason (`warranty.approve`), complete; a replacement issues stock from a chosen warehouse (cost of goods sold); append-only service history; every step audited |
| 6 | Serial number linkage | Done | Serial-numbered items are claimed by a serial sold on that line, one per claim, one open claim per serial; a replacement names the serial issued |
| 7 | Employee records and branch assignments | Done | `Employee` (`EMP-0001`, optional login link), departments, dated `BranchAssignment` (one current main branch); personal details only for `employees.manage`, pay only for `payroll.view`; `/api/v1/employees/`, `/api/v1/departments/`, `/erp/employees`; ADR-0015 |
| 8 | Shifts, attendance and leave records | Done | Shifts (no overlaps), one attendance record per person per day (corrections need a reason, audited before and after), leave requests asked by the branch and decided by HR, configurable paid and unpaid leave types; `/api/v1/shifts/`, `/api/v1/attendance/`, `/api/v1/leave-requests/`, `/api/v1/leave-types/`, `/erp/attendance`, `/erp/leave` |
| 9 | Payroll records and commissions | Done (records only, not statutory) | Dated pay terms with configurable allowance and deduction components and a commission rate; monthly runs pro-rate joiners and leavers, deduct approved unpaid leave and add commission on net sales; approved by a second person; not posted to the ledger; `/api/v1/pay-components/`, `/api/v1/payroll-runs/`, `/erp/payroll`; definitions in `docs/development/KPI_DEFINITIONS.md` |
| 10 | Sales, stock, purchasing, customer and finance dashboards | Done | `/api/v1/dashboards/{sales,stock,purchasing,customers,finance}/`: headline figures, a daily series and breakdowns, each built from the same queries as the reports; `/erp/reports`; ADR-0016 |
| 11 | CSV, XLSX and PDF report exports | Done | Ten reports at `/api/v1/reports/` (sales summary, sales by employee, refunds, product profitability, stock valuation, low stock, slow-moving stock, purchase analysis, customer balances, warranty claims) with date, branch, warehouse, category and channel filters; `?export=csv`, `xlsx` or `pdf` needs `reports.export` and is audited (`report.exported`); `/erp/reports/[key]` |
| 12 | KPI and report definitions | Done | `docs/development/KPI_DEFINITIONS.md`: every figure on every report and dashboard, with its source records, dates, scope and known limits |

### Phase 9 acceptance criteria

| Criterion | Evidence |
|---|---|
| Refunds cannot exceed original refundable amounts | Online: a return cannot ask back more than was handed over less open requests (`over_returned`), and the refund is capped at the paid total less refunds (`over_refund`; `request_refund` refuses more than is left of the payment). Till and credit notes: checks from Phases 4 and 8. `apps/returns/tests/test_returns.py` |
| Returned stock is not sellable until disposition approval | Online returns, credit notes and till returns all receive into the quarantine bucket; only an inspection with `inventory.approve` moves them to on-hand. `test_a_return_is_authorised_received_inspected_and_refunded`, `test_credit_notes_reduce_the_invoice_and_return_goods_at_cost` |
| Warranty eligibility uses the original sale and policy snapshot | Cover comes from the policy assigned on the sale day and runs from the sale (or hand-over) date; the claim copies the policy, purchase date and end of cover. `test_policies_are_fixed_and_coverage_follows_the_day_of_sale` (a later 3-month policy leaves an earlier 12-month sale alone), `test_claims_respect_quantity_period_and_branch` (over-claiming and expired cover refused), `test_a_claim_is_inspected_decided_and_replaced_from_stock` |
| Reports reconcile to underlying source records | New reconciliation row "Online returns taken back"; the return test checks the whole reconciliation and the inventory reconciliation. The management reports are checked against their sources: sales totals equal the till, online and invoice records summed directly (`test_sales_reports_reconcile_to_sales_and_follow_branches`), stock valuation equals the stock ledger value in the inventory reconciliation (`test_stock_reports_equal_the_stock_ledger`), and every dashboard figure equals the matching report total (`test_dashboards_match_their_reports_and_permissions`) |
| Reports respect roles and scope | Each report names the permissions it needs; branch reports show only the user's branches and stock reports only their warehouses; cost and margin need `products.view_cost`; exports need `reports.export` and are audited. `test_exports_need_permission_and_are_audited` and the tests above |
| Employee data is restricted by role | Branch managers see only the employees working in their branch, without personal details; cashiers see none; HR sees personal details but not pay; only organization-wide payroll staff see pay and payroll runs; moving an employee moves who sees them; audit records name changed fields without values. `test_employee_data_is_restricted_by_role`, `test_payroll_records_are_configurable_not_statutory_and_need_a_second_person`; browser test `frontend/e2e/hr.spec.ts` |
| Payroll is not represented as legally compliant unless separately validated | Every payroll response has `statutory: false` and a disclaimer ("not statutory payroll and not a WPS salary file"), shown on every payroll screen; runs are records, not posted to the ledger and no WPS file is produced (ADR-0015). Checked in the payroll test and the browser test |

New permission keys: `attendance.view`, `attendance.manage`, `payroll.view`, `payroll.manage` and `payroll.approve` (and new meanings for `employees.view` and `employees.manage`). Branch managers hold `employees.view`, `attendance.view` and `attendance.manage` for their branch; HR managers hold the employee and attendance keys organization-wide; accountants hold `employees.view`, `payroll.view` and `payroll.manage`; only the owner (and general manager) holds `payroll.approve`. The seed adds an `hr.manager` login, departments, leave types (annual, sick, unpaid), pay components and four employees, with sample pay terms for Doha Cashier.

New permission keys: `warranty.view`, `warranty.claim`, `warranty.approve` and `warranty.policy`. Branch managers hold view, claim and approve; cashiers and salespeople hold view and claim; the owner holds all four. `seed_access` adds the keys but does not change roles that already exist, so in a database created before Phase 9 an administrator adds them to the roles on the Roles screen.

## Phase 8 checklist

| # | Task | Status | Where |
|---|---|---|---|
| 1 | Customer profiles and business account records | Done | `Customer` gains commercial registration, tax number, notes, payment terms, credit limit and hold; `/erp/customers/[id]` |
| 2 | Contacts and multiple addresses | Done | `CustomerContact` (one primary), `CustomerAddress` (billing, delivery or site; one default); `/api/v1/customer-contacts/`, `/api/v1/customer-addresses/`; branch salespeople add and edit them, archiving is organization-wide |
| 3 | Customer groups and price list assignments | Done | Groups and lists from Phase 2; `GET /api/v1/customers/{id}/price-lists/` shows the effective price type and the lists for the customer and their group |
| 4 | Statements and purchase history | Done | `GET /customers/{id}/statement/` (ledger statement, open invoices with days overdue, ageing on screen); `GET /customers/{id}/history/` (till sales, online orders, quotations, orders, invoices in branches the user may see) |
| 5 | Quotations and approval | Done | `Quotation` (`QT-`), draft → submit → approved, or waiting for approval when a line has a discount or price its maker may not give; approve/reject need `sales.approve` (new); revise, accept, cancel; expiry date; `/erp/quotations` |
| 6 | Quotation conversion to sales order | Done | `POST /quotations/{id}/convert/` copies every line verbatim into a draft `SalesOrder` (`SO-`), one-to-one links on the order and each line |
| 7 | Credit limits and credit approval | Done | `set-credit` (`customers.credit`, new, organization-wide) with a reason and a `CreditChange` history; confirm refuses over the limit or on hold (409); override with a reason and `customers.credit_override` (new) records a `CreditOverride` and audits it |
| 8 | Credit exposure calculation | Done | `orders/credit.py`: posted receivables + invoices still posting + confirmed orders not yet invoiced; `GET /customers/{id}/credit/`, `GET /sales-orders/{id}/credit-check/` |
| 9 | Payment terms and due dates | Done | Terms on the customer, copied to each quotation and order (can be changed per document); invoices (`CI-`) are due on invoice date + terms; the due date is on the receivable line, so ageing uses it |
| 10 | Reminders and communication history | Done | `Communication` log (append-only; calls, emails, visits, meetings, notes); daily `customers.send_overdue_reminders` (once a week per customer, email or "call the customer"); manual `send-reminder` |

### Phase 8 acceptance criteria

| Criterion | Evidence |
|---|---|
| Exposure includes outstanding balances and commitments | `test_credit_exposure_counts_balances_and_commitments_and_overrides_are_audited` (a posted invoice, an invoice not yet posted and a confirmed order each count; a receipt reduces it); `test_retail_customer_pays_in_advance_to_buy_on_account` (an advance payment makes room) |
| Credit checks are concurrency-safe | `test_parallel_confirmations_cannot_both_use_the_same_credit`: three threads confirm 555.00 each against a 1000.00 limit on real PostgreSQL; exactly one succeeds, two get 409 (the customer row is locked during the check) |
| Overrides require permission, a reason and an audit record | Same exposure test: without a reason 409; a salesperson with a reason gets 403 and `credit.override_refused` is audited; a branch manager with a reason confirms, a `CreditOverride` row and `credit.overridden` are recorded; a hold is refused the same way. Browser test: the salesperson sees no override field, the manager confirms with a reason |
| Quotations preserve their terms and price snapshots | `test_quotation_keeps_its_prices_and_converts_line_for_line` (prices, sources, snapshot and terms unchanged after the price list changes); `test_expired_quotations_cannot_be_accepted_and_drafts_reprice` (only a revised draft is repriced; an expired quotation cannot be accepted) |
| Accepted quotations convert without duplicating or losing lines | Conversion test: same number of lines, each linked one-to-one with the same quantity, unit, price and total; a second conversion is 409 `already_converted`; database one-to-one constraints on the order and the lines |
| Gate: validate retail, wholesale and contractor scenarios | **Pending owner review.** Automated: `frontend/e2e/customers.spec.ts` runs all three (see the verification log). The owner should walk through them on the development data |

Also tested: `test_partial_invoicing_issues_stock_posts_receivables_and_reconciles` (two part invoices, stock issued from the reservation, receivable with due date, the last part takes the exact remainder, inventory and source reconciliations at zero), `test_cancelling_a_confirmed_order_releases_its_stock`, `test_documents_are_scoped_to_branches` (another branch's salesperson cannot see or create; anonymous 403; delivery staff 403), `test_contacts_and_addresses_keep_one_primary_and_one_default`, `test_credit_changes_need_permission_and_keep_history`, `test_communication_log_statement_history_and_price_lists`, `test_overdue_reminders_are_emailed_once_a_week`.

New permission keys: `customers.credit`, `customers.credit_override`, `sales.approve`. Branch managers gain `customers.credit_override` (and `sales.approve` through the sales module); accountants gain `customers.credit`; salespeople hold `customers.view` and `customers.manage`. The seed adds a `doha.sales` login (Salesperson at DOH), credit terms for Al Noor Contracting (50,000, 30 days) with contacts and addresses, a wholesale trade customer (Gulf Fixings Trading, 20,000, 15 days) and a retail customer with no credit (Fatima Al-Kuwari).

All 10 tasks are done. The phase is not complete until the owner has validated the three scenarios (the gate).

### Phase 8 follow-ups (added at the owner's request)

| Item | Where | Evidence |
|---|---|---|
| Selling on account at the till | New payment method `on_account` (only with a chosen customer). The customer row is locked and credit checked inside the sale; going over needs a reason and `customers.credit_override`, held by the cashier or given by a manager's approval at the till (`customers.credit_override` is now approvable). The sale gets a due date (today + the customer's terms) and posts a receivable referenced by the sale number. Returns of on-account sales can go back to the account, never more than was charged. New reconciliation row "Till sales on account, less returns" | `test_till_sale_on_account_checks_credit_and_posts_a_receivable`, `test_till_returns_go_back_to_the_account_and_reconcile` |
| Quotation PDF | `GET /api/v1/quotations/{id}/pdf/` (ReportLab): the stored lines, prices, discounts, terms and validity; a quotation that is not approved is marked "not a valid offer". **PDF** link on the quotation page | `test_quotation_pdf_is_what_was_quoted` (a PDF, branch-scoped, anonymous 403) |
| Credit notes against a sales invoice | `SalesCreditNote` (`CN-`), `POST /api/v1/sales-invoices/{id}/credit-note/` (`sales.refund` in the branch, reason required). Each line credits quantity × the invoice price (the last credit takes the exact rest); goods ticked "goods returned" come back into quarantine at the cost they were issued at, out of sellable stock until someone with `inventory.approve` in the warehouse restocks them or marks them damaged (`POST /api/v1/sales-invoices/{id}/credit-disposition/`, audited; pending ones listed on the Customer returns page with `?credit_pending=true`); otherwise only the amount is credited. The receivable shrinks on the invoice's own reference, and exposure drops at once. New reconciliation row "Credit notes on account". Invoice page `/erp/sales-invoices/[id]` | `test_credit_notes_reduce_the_invoice_and_return_goods_at_cost` |

## Phase 7 checklist

| # | Task | Status | Where |
|---|---|---|---|
| 1 | Accounting policies documented | Done (draft) | `docs/accounting/ACCOUNTING_POLICY.md`: principles, starting chart, mappings, what each event posts, periods, open items, the 11 scenarios for the accountant. **Not approved yet** |
| 2 | Chart of accounts | Done | `Account` (type, category, control flag, Arabic name); `accounting/chart.py` starting chart; `/api/v1/accounting/accounts/`; `/erp/accounting/chart` (accounts and dated mappings) |
| 3 | Fiscal years and periods | Done | `FiscalYear` with 12 monthly `Period`s; `/api/v1/accounting/fiscal-years/`, `/api/v1/accounting/periods/`; `/erp/accounting/periods` |
| 4 | Journal entries and lines | Done | `JournalEntry`, `JournalLine` (4 decimals, branch, customer or supplier, reference, due date); `/api/v1/accounting/journals/`; `/erp/accounting/journals` |
| 5 | Posting service with balance validation | Done | `accounting/posting.py` (`post_journal`, `validate_lines`); database trigger refuses an unbalanced posting |
| 6 | Immutable posted journals and reversal workflow | Done | Triggers in `0002_journal_integrity`; model and QuerySet guards; `reverse` keeps both journals linked; manual journals reversed, expenses and payments voided |
| 7 | Source-event posting with duplicate prevention | Done | `PostingEvent` outbox, unique per source; Celery task after commit plus a one-minute beat; journal unique per source; failures kept with a reason and retried at `/erp/accounting/events` |
| 8 | Sales, COGS, purchase, inventory and return mappings | Done | `accounting/rules.py`: stock movements (every type), till sales, returns, cash in/out and counts, online payments and refunds, deliveries and collections (with delivery charges), supplier bills and cancellations; dated `AccountMapping` |
| 9 | Customer receivables and supplier payables | Done | Receivable and payable lines carry the party, document reference and due date; open items per party and document (`/api/v1/accounting/open-items/`) |
| 10 | Payment allocation | Done | `PartnerPayment` and `PaymentAllocation` (supplier payments and customer receipts, checked against open items under a lock; the rest stays unallocated); `/erp/accounting/payments` |
| 11 | Expenses and cash/bank accounts | Done | `CashBankAccount`, `Expense` (posted at once, voided with a reversal); `/erp/accounting/expenses`, `/erp/accounting/bank` |
| 12 | Bank reconciliation foundation | Done | `BankStatementLine` entered by hand and matched one-to-one to a ledger line of the same amount; ledger against statement balance with the open items that explain the difference |
| 13 | Period closing and lock controls | Done | Close (refused while postings or drafts wait), reopen, lock (final, in order); late postings need `accounting.lock_period` |
| 14 | General ledger, trial balance, P&L and balance sheet | Done | `accounting/reports.py`; `/api/v1/accounting/reports/…`; `/erp/accounting/reports` (P&L by branch as the cost centre) |
| 15 | AR/AP ageing and statements | Done | Ageing by due date (not due, 1–30, 31–60, 61–90, over 90) and party statements with opening and closing balances |
| 16 | Reconcile accounting inventory to the inventory valuation ledger | Done | Inventory reconciliation (per branch, plus goods in transit, and postings still waiting) and a source reconciliation of eight operational totals against the ledger |

### Phase 7 acceptance criteria

| Criterion | Evidence |
|---|---|
| Every posted journal balances | `test_database_refuses_to_post_an_unbalanced_journal` (raw SQL posting of an unbalanced, one-line or zero journal is refused by the trigger); `validate_lines` refuses unbalanced drafts; trial balance `balanced` in every scenario test and in the browser test |
| Posted journals cannot be edited | `test_posted_journals_balance_and_cannot_be_changed` (model save, delete, QuerySet update and raw SQL update, delete and line insert are all refused); the browser test checks a posted journal offers no edit |
| Reversals preserve audit history | `test_reversal_preserves_history` (both journals stay posted and linked, a second reversal is refused, the net is zero); browser test posts and reverses a journal and follows the links both ways |
| Duplicate source events cannot create duplicate journals | `test_duplicate_source_events_do_not_duplicate_journals` (repeated enqueue, repeated processing and a second journal for the same source are refused by unique constraints) |
| Locked periods reject unauthorized postings | `test_closed_and_locked_periods_refuse_postings` (closed: refused unless `accounting.lock_period` chooses to post into it; locked: refused for everyone, cannot reopen); `test_late_events_move_to_an_open_period_and_close_waits_for_them` |
| Sales, COGS, inventory and payment postings reconcile | `test_till_sale_return_and_count_reconcile`, `test_purchases_payables_payments_and_returns`, `test_partial_deliveries_recognise_revenue_and_the_delivery_charge_once`, `test_refund_before_shipping_cancels_the_payment`: source and inventory reconciliations show zero differences; on the development database after every browser test ran, all eight source rows and inventory reconcile |
| Reports reconcile to general ledger lines | Every report reads posted journal lines only (`reports.posted_lines`); `test_expenses_bank_reconciliation_and_statements` checks the trial balance, P&L, balance sheet, ageing and statement against the expected ledger amounts |
| Gate: an accountant validates the accounting scenarios before production use | **Pending.** A human step. The scenarios and a sign-off line are in `docs/accounting/ACCOUNTING_POLICY.md` section 8 |

Also tested: `test_control_accounts_reject_manual_journals`, `test_accounting_api_permissions` (a branch-scoped grant is refused on every accounting endpoint, a cashier gets 403, the accountant can read and post), `test_payments_and_expenses_need_record_payment`. Phase 6's "delivery charges are represented correctly in the sale and accounting flow" is now met: the fee is credited to Delivery charges (4100) once, with the first delivery or at collection, and reconciles to the orders' fees.

New permission keys: `accounting.manage` and `accounting.record_payment`; `accounting.view`, `accounting.post_journal` and `accounting.lock_period` now have their Phase 7 meaning. Every accounting permission is checked organization-wide. The seed adds an `accountant` login (Accountant role, organization-wide).

All 16 tasks are done. The phase is not complete until the accountant has validated the scenarios (the gate).

## Phase 6 checklist

| # | Task | Status | Where |
|---|---|---|---|
| 1 | Fulfilment orders and picking lists | Done | `apps/delivery`: `PickList`, `PickListLine`; `/api/v1/pick-lists/` (create from an order, confirm, cancel); `/erp/pick-lists` and `/erp/pick-lists/[id]` |
| 2 | Reservation-to-pick workflow | Done | `services.create_pick_list` lists the active reservations (location and lot) for what is not yet picked; stock stays reserved until delivered |
| 3 | Partial fulfilment | Done | Short picks, part deliveries and refused goods; per-line `picked_quantity` and `delivered_quantity`; order fulfilment `partially_fulfilled` until every line is delivered |
| 4 | Delivery zones and charge rules | Done | `DeliveryZone` (base fee, free from a subtotal, heavy-load fee above a weight); zone chosen at checkout and priced on the server; `/erp/delivery-setup` |
| 5 | Driver and vehicle records | Done | `Driver` (optionally linked to a staff login), `Vehicle` (plate, type, capacity) per branch; `/api/v1/drivers/`, `/api/v1/vehicles/` |
| 6 | Delivery assignment and scheduling | Done | `POST /api/v1/deliveries/<id>/schedule/` (date, slot, driver, vehicle; vehicle capacity per date and slot); `GET …/crew/` lists the branch's drivers and vehicles with their booked load |
| 7 | Dispatch and delivery status transitions | Done | planned → scheduled → out for delivery → delivered or failed; cancel before dispatch; every step in `DeliveryEvent` and the audit log |
| 8 | Proof of delivery | Done | Recipient name plus signature (drawn on screen) or photo, optional GPS and accepted quantities; PNG or JPEG only, 5 MB; private storage streamed by `GET …/proof/<signature|photo>/` |
| 9 | Failed delivery and rescheduling | Done | `fail` with a reason code; the goods stay picked and reserved; `schedule` again sends it out on a new attempt |
| 10 | Customer notifications | Done | Scheduled, on its way (with the driver), delivered and failed emails in the order's language; a delivery timeline on the customer's order page |
| 11 | Delivery operations dashboard | Done | `/api/v1/delivery-dashboard/` and `/erp/deliveries` (orders to pick and to plan, the day's deliveries by status and driver, failed ones to reschedule); `/api/v1/delivery-report/` and `/erp/delivery-report` (by driver and zone, first-attempt success); `/erp/my-deliveries` for drivers |

### Phase 6 acceptance criteria

| Criterion | Evidence |
|---|---|
| Orders can be fulfilled from an authorized warehouse | `test_permissions_follow_the_fulfilling_warehouse_and_the_assigned_driver` (a supervisor of another branch gets 403 or 404; a cashier gets 403; a driver sees only their own deliveries); `test_pickup_orders_are_not_delivered`; the pick list names the reserved locations in the fulfilling warehouse (`test_gate_online_order_picked_dispatched_and_delivered`) |
| Partial fulfilment does not incorrectly close outstanding lines | `test_partial_pick_and_partial_delivery_keep_the_rest_open` (6 of 10 picked, 4 accepted: the order stays confirmed and partly delivered, 6 stay reserved, the next pick list asks only for the 4 never picked, the order completes after the second delivery, and the ledger reconciles); database check `0 <= delivered <= picked <= base_quantity` |
| Delivery status is distinct from payment and order status | Separate `Delivery.status`; the gate test checks the order stays confirmed and paid while out for delivery and completed and paid after; the customer page shows the three order statuses plus each delivery |
| Proof of delivery is stored and access-controlled | `test_proof_is_required_and_checked` (no proof, a fake image or a blank name is refused; no double delivery); the permissions test (staff in scope and the driver may open the file, another branch gets 404, anonymous 403; no-store caching); the browser gate test checks the same |
| Delivery charges are represented correctly in the sale and accounting flow | `test_zone_charges_reach_the_checkout_total` (zone fee, free threshold, heavy-load fee, zone required at checkout; the order total includes the fee and the database checks `total = subtotal + delivery_fee`). Since Phase 7 the fee also posts to Delivery charges (4100) once per order (`test_partial_deliveries_recognise_revenue_and_the_delivery_charge_once`) |
| Gate: an online order through picking, dispatch and delivery confirmation | Browser test "gate: an online order is picked, dispatched and delivered with proof" (`frontend/e2e/delivery.spec.ts`) and `test_gate_online_order_picked_dispatched_and_delivered` |

Also tested: `test_failed_delivery_is_rescheduled_and_reported` (Arabic failure email, reschedule, second attempt, history, report), `test_vehicle_capacity_and_branch_are_checked`, `test_refund_waits_for_the_road_and_cancels_open_deliveries`, `test_dashboard_lists_work_to_do`, `test_zones_drivers_and_vehicles_are_managed_in_scope`.

New permission keys: `deliveries.view`, `deliveries.pick`, `deliveries.dispatch`, `deliveries.deliver`, `deliveries.manage`. Branch Manager gets all five; Warehouse Supervisor gets view, pick, dispatch and deliver; Inventory Manager gets view; Delivery Staff gets deliver. Zones need `deliveries.manage` organization-wide.

All 11 tasks are done; the accounting part of the charges criterion was completed in Phase 7.

## Phase 5 checklist

| # | Task | Status | Where |
|---|---|---|---|
| 1 | Public product and category APIs | Done | `apps/shop/api.py`: `/api/v1/shop/config/`, `categories/`, `products/` (filters, sorting, brand facets), `products/<slug>/`, `sitemap/`. Retail prices and stock labels only |
| 2 | Responsive storefront shell and navigation | Done | `src/app/(store)/[lang]/layout.tsx`, `src/components/store/shell.tsx` (search, language switch, account, cart count) |
| 3 | Category, search and product detail pages | Done | `/[lang]`, `/[lang]/c/[slug]`, `/[lang]/search`, `/[lang]/p/[slug]` (server-rendered) |
| 4 | Product filters and sorting | Done | Brand, in stock only; best match, name, price both ways, newest; kept in the address bar |
| 5 | Cart persistence with server-side price validation | Done | `Cart` per session or account, `PUT /api/v1/shop/cart/` stores items, units and quantities; every read reprices and checks stock; guest cart merges on sign-in |
| 6 | Customer registration and login | Done | `ShopAccount` (separate from staff users), `/api/v1/shop/account/` register, login, logout, profile; rate limited; `/[lang]/account` |
| 7 | Guest checkout policy | Done | `StoreSettings.allow_guest_checkout`; when off, a guest checkout is refused with `sign_in_required` and the page asks the customer to sign in |
| 8 | Delivery or pickup selection | Done | Delivery from one warehouse with a flat fee and optional free-delivery threshold, or pickup at chosen warehouses; stock is checked where the order will be fulfilled |
| 9 | Online order creation | Done | `POST /api/v1/shop/checkout/`: idempotency key, `expected_total` check, stock reservation, `WEB-000001` numbers, unpaid orders expire |
| 10 | Payment provider abstraction with a sandbox adapter | Done | `apps/payments/providers/` (`PaymentProvider` protocol, `SandboxProvider`); hosted test page `/sandbox-pay/[ref]` |
| 11 | Webhook verification and idempotency | Done | `POST /api/v1/payments/webhooks/<provider>/`: HMAC signature with a time limit; events stored once by (provider, event id); late or second payments refunded automatically |
| 12 | Customer order history and tracking | Done | `/[lang]/account` (my orders), `/[lang]/orders/[number]` (status, pay now, cancel, payments and refunds), `/[lang]/track` (number and email) |
| 13 | SEO metadata, sitemap and robots | Done | Titles, descriptions, canonical and language alternates, schema.org `Product` data; `src/app/sitemap.ts`, `src/app/robots.ts` |
| 14 | Complete Arabic translation and RTL support | Done, needs native review | `src/lib/i18n.ts` (every storefront string in both languages, checked by a test); Arabic pages are right to left. The ERP and the till stay English |

Staff side: `/erp/online-orders` and `/erp/online-orders/[id]` (mark ready, hand over, cancel, refund), `/erp/store-settings`, and "Sell in the online store" plus a web address on each product. Customer emails (placed, paid, ready, cancelled, refunded) in the order's language, sent once by a Celery task.

### Phase 5 acceptance criteria

| Criterion | Evidence |
|---|---|
| Never trust browser prices | `test_cart_is_priced_on_the_server` (a `unit_price` sent by the browser is ignored), `test_browser_prices_are_never_trusted` (a changed total is refused with 409 `price_changed`); the cart sends only items, units and quantities (`shop.test.ts`) |
| Stock is reserved through the same inventory services the POS uses | `test_order_reserves_stock_and_payment_confirms_it`, `test_reserved_stock_cannot_be_sold_twice`, `test_pickup_order_is_handed_over_and_issues_stock`, `test_unpaid_orders_expire_and_release_stock`, `test_parallel_orders_never_reserve_more_than_is_free` (parallel orders on real PostgreSQL); allocation is `sales.services.allocate_stock`, reservations are `inventory.reserve`, and handover posts `SALES_ISSUE` through `post_movements` |
| Duplicate payment events do not duplicate orders, payments or journals | `test_duplicate_and_forged_webhooks_change_nothing`, `test_the_same_event_delivered_twice_at_once_is_applied_once`, `test_duplicate_checkout_returns_the_same_order`, `test_a_payment_after_cancellation_is_refunded_automatically`; unique indexes on `payments_paymentevent` and `payments_onlinepayment`. No journals are posted yet (Phase 7) |
| The customer sees accurate order, payment and fulfilment status | The order page shows the three statuses separately; the browser tests check them after payment, after a declined payment, after a refund and after handover |
| English and Arabic checkout are both usable | Browser tests "gate: a guest buys online…" (English) and "Arabic checkout: a declined payment is retried, then the order is picked up" (`frontend/e2e/shop.spec.ts`) |
| Gate: complete a sandbox online purchase and refund test | Browser test "gate: a guest buys online with the sandbox, a manager refunds, the customer sees it" |

New permission keys: `orders.fulfil` (Branch Manager, Cashier) and `ecommerce.manage` (Business Owner and General Manager; store settings need it organization-wide). Online orders are viewed with `sales.view`, cancelled with `sales.cancel` and refunded with `sales.refund` in the order's branch.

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
| 13 | Hardware test: barcode scanner and receipt printer | **Pending the owner (on hold at the owner's request)** | The software side is tested in the browser (scan field with Enter, print layout and print call). A supervised test with the shop's chosen scanner and printer has not been done |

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

## Phase 10 follow-up fixes (27 December 2026)

Found in a review of v1.0.0, so they are not in that tag:

- In production the audit log recorded the proxy's address instead of the visitor's. It now reads the address Caddy adds to `X-Forwarded-For`, and ignores anything the visitor wrote there. The rate limits use the same rule (`TRUSTED_PROXY_COUNT`, 1 in production, 0 in development).
- The proxy sent a one-year HTTPS-only (HSTS) rule whatever `DJANGO_SECURE_HSTS_SECONDS` said. It now follows that setting and starts at 5 minutes.

## Phase 10 verification log (26 December 2026, production images in Docker on Windows)

The production stack (`docker-compose.prod.yml`) was started for the first time, with the shop work of PR 7 merged in. It did not work as written. Found and fixed:

- The web app's health check used `localhost`, which is IPv6 in the image, so the proxy never started.
- `packaging` was missing from the production image, so the worker and scheduler crashed.
- The web app's internal API calls were refused (host name, then the HTTPS redirect), so product and category pages failed.
- The private files and scheduler volumes were not writable.
- The content security policy blocked product images, which are https links.
- `restore.sh replace` stopped before starting the application again; `ops_check` could not see backups on Linux.
- The sitemap and robots.txt gave `localhost` addresses.
- Django 5.2.19 had 7 published vulnerabilities; now 5.2.20. Pillow 13.0.0 has one with no fixed release yet (CVE-2026-137940).
- The four public endpoints of PR 7 (buy again, quick order, two for recommendations) were reviewed and added to the permission review.

Results:

- Backend `pytest --ds=config.settings.test`: 362 passed. `ruff`, `mypy`, `makemigrations --check` and the OpenAPI comparison: clean. The small web and Compose fixes for the internal API calls and the sitemap came after this run.
- Frontend `eslint`, `tsc`: clean. `vitest`: 127 passed. `npm audit`: no known vulnerabilities.
- Playwright on a fresh production install over HTTPS: 26 passed, with the sign-in rate limit raised for the test. Outdated selectors and texts in four spec files were updated. In an earlier run on a much-used database one test in `customers.spec.ts` failed; the cause was not confirmed, and it passed on the fresh install.
- `backup.sh`, `restore.sh check` and `restore.sh replace` passed; a damaged backup was refused.
- Not done: a real server, real certificates and email, UAT, and the rollback rehearsal.

## Phase 10 verification log (2 December 2026, Linux)

- Backend `pytest`: 344 passed. 16 new: settings refuse unsafe values and `check --deploy` passes, the ops endpoint and `ops_check` alerts, backup age, Sentry scrubbing, email retries, the permission review across every endpoint, the section 14 business scenario, query-count guards, and the go-live import and `create_organization` commands.
- The flaky `test_ping_task_runs_eagerly_in_tests` (seen in Phase 9) is fixed. Cause: the concurrency tests queue eager tasks from several threads at once, which can leave Celery's process-wide "inside a task" flag on, so a later `result.get()` failed. It failed every time when run after `apps/inventory/tests/test_concurrency.py`; an autouse fixture in `backend/conftest.py` now resets the flag after each test, and the same pair passes.
- `ruff check`, `ruff format --check`, `mypy` (263 files), `makemigrations --check`, OpenAPI schema validation (`make schema`, fail on warnings): clean. `pip-audit` and `npm audit`: no known vulnerabilities.
- Frontend `eslint`, `tsc --noEmit`, `prettier --check`: clean. `vitest`: 78 passed. `next build`: succeeded.
- Playwright against the production standalone build (with the content security policy) on a fresh database: 25 passed.
- `docker compose -f docker-compose.prod.yml config` and `caddy validate` on `deploy/Caddyfile`: valid.
- Backup and restore drill: `scripts/backup.sh`, then `scripts/restore.sh check` and `replace` passed; a damaged backup was refused at the checksum step. `verify_integrity` clean afterwards.
- Load test (`scripts/perf/load_test.py`, 10 users for 60 seconds, 3 API workers): median about 120 ms, 76 requests a second, no errors, exactly 60 sales of the 60 bags in stock; `verify_integrity` clean afterwards.
- Not done (needs the owner): a production server, UAT, the release and rollback rehearsal on staging, and a load test on the real server.

## Phase 9 verification log, HR and analytics (2 December 2026, Linux)

- Backend `pytest`: 328 passed. 7 new since the returns and warranty log: 3 in `apps/employees`, 4 in `apps/reporting` (sales reports reconcile to the sales records and follow branches, stock reports equal the stock ledger, exports need `reports.export` and are audited, dashboards match their reports and permissions).
- `ruff check`, `ruff format --check`, `mypy`, `makemigrations --check`, OpenAPI schema validation (`make schema`, fail on warnings): clean.
- Frontend `eslint`, `tsc --noEmit`: clean. `vitest`: 76 passed. `next build`: succeeded.
- Fresh development database, then Playwright one file at a time: 25 browser tests passed. New: `hr.spec.ts` (HR adds an employee; the branch records and corrects attendance and asks for leave; HR approves it; the accountant works out the month, which carries the not-statutory notice and cannot be approved by the same person) and `reports.spec.ts` (the owner's sales dashboard equals the sales summary total and the profitability report exports as CSV, XLSX and PDF; a branch manager sees branch reports only and cannot export; a cashier has no reports). In the first full run, one test in `customers.spec.ts` (the credit note follow-up) failed once; it passed on its own on a fresh database and in a second full run, and nothing in this slice touches it, so the cause is not known.

## Phase 9 verification log, returns and warranty (2 December 2026, Linux)

- Backend `pytest`: 321 tests; 320 passed and `test_ping_task_runs_eagerly_in_tests` failed once in the full run, then passed on its own (it is sensitive to the Celery worker running on the same machine). 6 new for Phase 9: 3 in `apps/returns`, 3 in `apps/warranty`.
- `ruff check`, `ruff format --check`, `mypy`, `makemigrations --check`, OpenAPI schema validation (`make schema`, fail on warnings): clean.
- Frontend `eslint`, `tsc --noEmit`: clean. `vitest`: 69 passed. `next build`: succeeded.
- Fresh development database (`migrate`, `seed_access`, `seed_dev_data`), then Playwright one file at a time: 23 browser tests passed. New: the return flow in `shop.spec.ts` (start a return on a collected order, authorise, receive, inspect, refund) and `warranty.spec.ts` (the owner creates a 12-month policy and puts cement on it; a cashier sells a bag, finds it covered, takes a claim and records the inspection; the manager approves a repair and completes it, with four history entries). `warranty.spec.ts` first failed on two test selectors (not on the app) and passed after they were fixed.

## Phase 8 verification log (2 December 2026, Linux)

- Backend `pytest`: 311 passed, against real PostgreSQL 16 (12 new for Phase 8: 8 in `apps/orders`, including a threaded concurrency test, and 4 in `apps/customers`).
- `ruff check`, `ruff format --check`, `mypy`, `makemigrations --check`, OpenAPI schema validation (`make schema`, fail on warnings): clean.
- Frontend `eslint`, `tsc --noEmit`: clean. `vitest`: 64 passed (11 new for quotation actions, credit refusals, invoice bodies and ageing). `next build`: succeeded.
- Fresh development database: `migrate`, `seed_access`, `seed_dev_data` (run twice to check it is idempotent).
- Playwright: 21 browser tests passed, run one file at a time with the Celery worker running, accounting last. New in `frontend/e2e/customers.spec.ts`: **contractor** (the accountant lowers Al Noor's limit with a reason; `doha.sales` quotes 10 boxes of screws at 5 % off, which waits for approval; `doha.manager` approves; the salesperson records the acceptance, converts it and is refused on confirm with no override field; the manager confirms with a reason and invoices; the invoice appears on the statement and in purchase history, the override in the credit record), **wholesale** (an order within the 20,000 limit is confirmed by the salesperson, who cannot invoice; the manager invoices one roll then the rest: partly invoiced, then invoiced), **retail** (a contact and a call are logged; an order on account is refused for a customer with no credit).
- After all browser tests: 26 postings, none failed or waiting; trial balance balanced; inventory reconciled; all source rows at zero, including "Sales invoiced on account" 594.00 (114.00 + 480.00).
- As before, Django, Celery and `next dev` ran on the host with PostgreSQL and Redis in Docker.

## Phase 7 verification log (1 December 2026, Linux)

- Backend `pytest`: 299 passed, against real PostgreSQL 16 (14 new for Phase 7: 12 in `apps/accounting`, 2 in `apps/delivery`).
- `ruff check`, `ruff format --check`, `mypy`, `makemigrations --check`, OpenAPI schema validation: clean.
- Frontend `eslint`, `tsc --noEmit`: clean. `vitest`: 53 passed (6 new for amount, draft and allocation checks). `next build`: succeeded.
- Fresh development database: `migrate`, `seed_access`, `seed_dev_data`. The seed installed the chart and this year's periods and posted the sample history automatically.
- Playwright: 18 browser tests passed, run one file at a time with the Celery worker running, accounting last. New in `frontend/e2e/accounting.spec.ts`: `accountant` sees no waiting or failed postings, drafts a rent journal (the screen shows a 0.01 difference until it balances; inventory is not offered), posts it, reverses it and follows the links both ways (this found and fixed a stale "Reverse" button on the original), then sees the trial balance and balance sheet balanced and the inventory and source reconciliations at zero, including delivery charges; a cashier has no Accounting link and gets 403 from the API.
- After all browser tests: 20 postings, none failed; trial balance and balance sheet balanced; inventory difference 0.0000; all eight source rows at zero (till sales 50.50, online payments 186.00, delivery charges 40.00, COGS 77.80, among others).
- As before, Django, Celery and `next dev` ran on the host with PostgreSQL and Redis in Docker.

## Phase 6 verification log (1 December 2026, Linux)

- Backend `pytest`: 285 passed (11 new for Phase 6), against real PostgreSQL 16.
- `ruff check`, `ruff format --check`, `mypy`, `makemigrations --check`, OpenAPI schema validation: clean.
- Frontend `eslint`, `tsc --noEmit`: clean. `vitest`: 47 passed (5 new for delivery helpers). `next build`: succeeded.
- `seed_dev_data` on the existing development database added the four zones, three drivers (one linked to the new `driver1` login), three vehicles and item weights.
- Playwright: 16 browser tests passed, 1 of them new (`frontend/e2e/delivery.spec.ts`): a guest orders two bags of cement for delivery to the Al Rayyan zone (40.00 fee) and pays; `central.store` creates and confirms the pick list, plans the delivery and schedules it on Rashid Khan and vehicle 123456; the customer sees it scheduled; `driver1` dispatches it from **My deliveries** and confirms it with a signature drawn on the screen; the proof image is served to the driver with no-store caching and refused to an anonymous browser; the customer sees the order completed, paid and delivered, received by the site foreman. The Phase 5 checkout test now chooses delivery by its radio button, because the checkout also has a delivery zone field.
- Checked at 390 px (driver's delivery page, Arabic checkout with zones) and 1280 px (deliveries dashboard, delivery setup): no sideways scrolling.
- As in Phase 5, Django, Celery and `next dev` ran on the host with PostgreSQL and Redis in Docker.

## Phase 5 verification log (1 December 2026, Linux)

- Backend `pytest`: 274 passed (23 new for Phase 5), against real PostgreSQL 16, including parallel orders racing for the same stock and the same webhook delivered twice at once.
- `ruff check`, `ruff format --check`, `mypy`, `makemigrations --check`, OpenAPI schema validation: clean.
- Frontend `eslint`, `tsc --noEmit`: clean. `vitest`: 42 passed (12 new for translations and cart helpers). `next build`: succeeded.
- `seed_dev_data` on a fresh database created the store settings and the business shop account.
- Playwright: 15 browser tests passed, 3 of them new (`frontend/e2e/shop.spec.ts`):
  - a guest searches in English, adds two bags of cement, checks out for delivery (the 30.00 fee is added), pays on the sandbox page and sees the order confirmed and paid; finds it again by number and email; `doha.manager` refunds it in the ERP; the customer's page then shows it cancelled and refunded;
  - in Arabic (right to left), a guest orders PVC pipe for pickup at the Industrial Area, declines the first payment, pays on the retry, and `ind.manager` marks it ready and hands it over; the customer sees it completed and handed over;
  - the contractor's shop account signs in, sees that business prices apply, and signs out.
- Pass at 390 px and 1280 px over the store home, Arabic product, category, cart, checkout, account and track pages, and the ERP online orders, order detail and store settings: no sideways scrolling and no browser console errors.
- The Docker images could not be rebuilt in this session (Docker Hub rate limit), so the browser tests ran against Django, Celery and `next dev` on the host, with PostgreSQL and Redis in Docker.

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

- **The accounting policy is a draft.** The starting chart and posting mappings need the accountant's approval (Phase 7 gate).
- Not built: a cash-flow statement, gross profit by product, an automated year-end close of profit to retained earnings (the balance sheet shows profit to date), bank statement file import and automatic matching, foreign-currency revaluation.
- Serial-tracked items cannot be sold on sales orders yet.
- A partly invoiced order cannot be closed short or cancelled; invoice the rest.
- Trade orders are invoiced and issued from stock but not routed to delivery yet.
- Quotation PDFs are in English and are not emailed from the system yet.
- Payment reminders use the console email backend until an email provider is configured.
- A stock movement posted in a period that has since been closed fails as a posting and waits for someone with `accounting.lock_period` to choose the period.
- The storefront is in English and Arabic; the Arabic text needs a review by a native speaker. The ERP and the till are English only.
- Online payments use the sandbox provider only. A real gateway (and its webhook secret) is a new provider class once the owner chooses one.
- Delivery is for online orders only. POS and trade sales cannot be delivered yet, and delivered goods cannot be returned online yet.
- There is no route planning or live driver tracking. The GPS position is recorded only when the driver confirms a delivery.
- Proof files are stored on the server's disk (`PRIVATE_MEDIA_ROOT`); production needs a private object store or a backed-up volume (Phase 10).
- Items without a recorded weight count as zero for vehicle capacity and heavy-load fees.
- A handed-over online order cannot be refunded online until returns of online orders exist; take the goods back first.
- Serial-tracked and non-stocked products are not sold online yet.
- Shop accounts have no password reset or email verification yet. Wishlists and quotation requests are not built.
- Customer emails use the console email backend until an email provider is configured; SMS and WhatsApp are not built.
- The storefront sets `lang` and `dir` on its own wrapper, because the root `<html>` element is shared with the ERP.
- Product images and documents are stored as https links. File uploads need object storage (Phase 10 configuration).
- Price snapshots are stored on sale, quotation and sales order lines.
- The till takes cash, card and bank transfer; sales on account go through sales orders.
- Receipts print through the browser. There is no direct ESC/POS printing or cash-drawer opening yet, and the supervised hardware test is pending.
- Line discounts on a suspended sale are entered again when it is resumed.
- A completed sale cannot be voided; it is corrected with a return.
- Card payments are recorded with the terminal's approval code. There is no card terminal integration.
- Tax is not modelled (Qatar has no VAT today).
- Changing a product's base unit is blocked once it has conversions or prices, and (with tracking) once it has stock movements.
- Movements are valued when posted. A back-dated receipt does not revalue later issues.
- Stock in transit is shown on stock levels but not included in valuation.
- `make e2e` clears the login rate limiter between test files, because the tests sign in more often than the limit allows.
- Branch-scoped users cannot yet manage staff in their own branch. User and role administration needs an organization-wide grant.
- Playwright tests are not in CI yet (they need the full stack).
- No account lockout beyond rate limiting (10 login attempts per minute per client IP).
- Password-reset email uses the console backend until an email provider is configured.
- `docker-compose.prod.yml`, Nginx and production deployment docs are Phase 10 work.
- Django's own post-response 4xx log lines show `request_id` as `-`.
