# Jhenaidah Building Materials & Hardware Platform

One integrated platform (ERP, POS and online store) for a multi-branch building materials and hardware business in Qatar.

The full product specification is in [`Jhenaidah_Building_Materials_Product_Development_Document.md`](Jhenaidah_Building_Materials_Product_Development_Document.md). Current progress is tracked in [`docs/development/IMPLEMENTATION_STATUS.md`](docs/development/IMPLEMENTATION_STATUS.md).

> **Status:** Phases 0 to 9 implemented and awaiting review. Phase 10 (production readiness) is prepared: the production stack, runbooks and checks are in place, and the production server, UAT and go-live approval wait for the owner. The starting chart of accounts and posting rules are a draft that the business's accountant must approve (`docs/accounting/ACCOUNTING_POLICY.md`). The Phase 4 hardware test is on hold.

## Stack

| Layer | Technology |
|---|---|
| API | Python 3.13, Django 5.2 LTS, Django REST Framework, drf-spectacular |
| Background jobs | Celery with Redis as broker |
| Database | PostgreSQL 16 |
| Web | Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS 4, TanStack Query, React Hook Form + Zod |
| Tooling | uv, Ruff, mypy, pytest, ESLint, Vitest, Playwright, Docker Compose, GitHub Actions |

Architecture: a modular monolith. One Django project with domain apps under `backend/apps/`, one Next.js app for ERP, POS and storefront. See [`docs/architecture/ARCHITECTURE_DECISIONS.md`](docs/architecture/ARCHITECTURE_DECISIONS.md).

## Quick start (Docker)

Requirements: Docker with Compose v2.

```bash
cp .env.example .env        # optional; Compose has working dev defaults
make up                     # or: docker compose up --build -d
make ps                     # every service should report (healthy)
make smoke                  # API readiness + Celery round trip
DEV_SEED_PASSWORD='pick-a-dev-password' make seed   # sample org, branches, users, products, prices
```

Then sign in at http://localhost:3000/login with one of the sample users (all use your `DEV_SEED_PASSWORD`):

| Username | Role and scope |
|---|---|
| `owner` | Business Owner, whole organization |
| `doha.manager` | Branch Manager, Doha Showroom (DOH) only |
| `doha.cashier` | Cashier, Doha Showroom only |
| `ind.manager` | Branch Manager, Industrial Area (IND) only |
| `central.store` | Warehouse Supervisor, Central Warehouse (WH-CEN) only |
| `stock.manager` | Inventory Manager, whole organization (approves adjustments) |
| `buyer` | Procurement Officer, whole organization (orders, does not receive) |
| `doha.sales` | Salesperson, Doha Showroom (DOH): quotations, sales orders and customer contacts |

The seed also creates 8 sample building materials (tiles, cement, rebar, cable, paint, screws, sand, pipe) with pack units, retail, wholesale, contractor and customer price lists, a contractor customer (`C-0001`) and a supplier. Try **Price check** with `CEM-OPC-50`, 600 bags and customer Al Noor.

It also posts opening stock into each warehouse with minimum levels, so **Stock** shows some items as low. To walk through the Phase 3 gate: sign in as `buyer`, create a purchase order for cement to WH-CEN, then sign in as `central.store`, open the order and record a receipt; the stock and movements pages show the new quantity.

The seed adds three tills: `DOH-1` and `DOH-2` in Doha and `IND-1` in the Industrial Area. To try the till, sign in as `doha.cashier`, open **Point of sale** (`/pos`), pick `DOH-1` and count a float. Scan or type `6281000000011` (cement) or `SCR-4X40`, press **Pay**, take cash and print the receipt. A discount or refund asks for a manager: `doha.manager` types their own password at the till. **Close register** asks for the counted cash and then shows the expected amount and the difference. Managers see sales, customer returns and register sessions in the ERP.

The online store opens at http://localhost:3000 (English at `/en`, Arabic at `/ar`). The seed turns it on: prices come from the Doha branch, delivery is from the Central Warehouse in four zones (Doha city 30.00 and free over 1000.00, Al Rayyan 40.00, Industrial Area 50.00, Al Wakrah 45.00, plus a heavy-load fee) and pickup is at the Doha and Industrial Area stores. Add something to the cart and check out as a guest; the test payment page offers **Pay (test)** and **Decline**. Sign in as `doha.manager` and open **Online orders** to refund it, or mark a pickup order ready and hand it over. The contractor customer has a shop account, `alnoor@example.com` with your `DEV_SEED_PASSWORD`, and sees its own prices in the cart.

The seed also sets up the books: the starting chart of accounts, this year's fiscal year (from 1 January) and the journals for everything above, posted automatically. Sign in as `accountant` and open **Accounting**: the overview shows automatic postings, **Reports** has the trial balance, profit and loss, balance sheet, ledger, ageing, statements and the reconciliations of the ledger to stock and to the till, online and delivery totals. Automatic postings are made by the Celery worker (`make up` starts it); without a worker they wait, and **Post waiting now** on the overview posts them.

Trade customers buy on account through quotations and sales orders. The seed gives Al Noor Contracting a 50,000.00 limit on 30-day terms, adds a wholesale trade customer (Gulf Fixings Trading, 20,000.00, 15 days) and a retail customer with no credit (Fatima Al-Kuwari). Sign in as `doha.sales`, open **Quotations**, quote screws (`SCR-4X40`) in boxes with a 5 % discount and submit: it waits for `doha.manager` to approve. Mark it accepted, convert it to a sales order and confirm it; an order over the customer's credit is refused, and only a manager can confirm it with a reason. A manager invoices the order (in parts or all at once); the invoice reaches the customer's statement on the customer page, with ageing, purchase history and the communication log. The quotation page has a **PDF** link to send the customer. On the invoice page a manager issues a credit note for goods returned (into quarantine at cost, restocked or marked damaged after inspection) or an allowance. At the till, a cashier can charge a sale to a trade customer's account with **On account**; over the limit, a manager approves it with a reason.

For an existing organization, `python manage.py setup_accounting <slug>` installs the chart, creates the fiscal year (`--year-start`) and posts the history already recorded (`--skip-history` to leave it out); `python manage.py post_accounting_events` posts what is waiting.

Password-reset and order emails are printed to the backend log in development (`make logs`).

| URL | What |
|---|---|
| http://localhost:3000 | Online store (redirects to `/en`) |
| http://localhost:3000/login | Staff sign-in, then the ERP administration at `/erp` |
| http://localhost:3000/status | Live system status page |
| http://localhost:8000/api/v1/health/ | API liveness |
| http://localhost:8000/api/v1/health/ready/ | API readiness (PostgreSQL + Redis), 503 when degraded |
| http://localhost:8000/api/v1/docs/ | Swagger UI (development only; staff-only elsewhere) |

Stop with `make down`. Database and Redis data live in named volumes and survive restarts. `docker compose down -v` deletes them.

## Running without Docker

Backend (needs PostgreSQL and Redis; `docker compose up -d db redis` is the easiest way):

```bash
cd backend
uv sync
cp ../.env.example ../.env   # then set DATABASE_URL / REDIS_URL / DJANGO_SECRET_KEY
uv run python manage.py migrate
uv run python manage.py runserver
uv run celery -A config worker -l info     # in another terminal
```

Frontend:

```bash
cd frontend
npm ci
API_INTERNAL_URL=http://localhost:8000 npm run dev
```

## Access control in one paragraph

Users get **roles** (sets of permission keys such as `branches.manage`) through **role assignments**, each scoped to the whole organization, one branch (including its warehouses) or one warehouse. The backend checks every request against these assignments, and lists only rows in the caller's scope. Hiding a screen is never the protection. The full model is in ADR-0004.

## Catalogue and pricing in one paragraph

A product has one or more variants, each with its own SKU, barcodes and reference prices per **base unit**. Pack units such as boxes or rolls are fixed **conversions** (`1 box = 1.44 m2`) that are deactivated and replaced, never edited. Every price comes from one backend service, `resolve_price`, which checks customer, customer-group, retail or wholesale, branch and promotion price lists, with quantity breaks and validity dates, then any manual price the user is allowed to give. See ADR-0006.

## Inventory and purchasing in one paragraph

Every stock change is a row in an append-only **movement ledger**; the database refuses edits and deletes, and mistakes are fixed with a reversing movement. Balances per location, item and lot are kept in step inside the same transaction, with row locks so two sales can never take the same unit, and database checks make negative stock impossible. Stock is valued at weighted average cost. Transfers, adjustments, stocktakes, purchase orders, goods receipts, supplier invoices and returns all post through one service, and approvals need a second person. `docker compose exec backend python manage.py check_stock_ledger` recomputes balances and average costs from the ledger and reports any difference; it changes nothing. See ADR-0007.

## Sales and POS in one paragraph

A cashier opens a **register session** with a counted float, and only they sell on it. The till sends items and quantities, never prices: the server prices every line, checks the total the cashier saw, takes cash, card or bank transfer payments that must add up exactly, issues stock in the same transaction and numbers the invoice per branch (`INV-DOH-000001`). Each checkout and refund carries an idempotency key, so a retried request returns the first sale instead of making a second one. Discounts, voids of suspended sales, refunds and cash paid in or out need the permission, or a manager typing their password at the till for a one-time approval. Returns go into quarantine at the cost they left with, until someone puts them back to stock or marks them damaged. Barcode scanners work as keyboards; receipts print from the browser on 80 mm paper. See ADR-0008.

To deliver an order, sign in as `central.store` and open **Deliveries**: create the pick list, confirm what was picked, plan the delivery and schedule it on Rashid Khan and a vehicle. Then sign in as `driver1`, open **My deliveries**, dispatch it and confirm it with a signature drawn on the screen (or a photo). The customer's order page shows each step. Zones, drivers and vehicles are under **Delivery setup** (sign in as `owner`).

## Delivery in one paragraph

Paid delivery orders keep their stock reserved until the customer receives it. A pick list names the reserved location and lot; a short pick leaves the rest for a later pick list. A delivery carries picked goods, is scheduled on a driver and vehicle of the order's branch (the vehicle's capacity is checked for the date and slot), goes out, and is confirmed with the recipient's name and a signature or photo, or recorded as failed and rescheduled. Confirming consumes the reservations and issues the stock; goods refused at the site stay picked for another delivery. Partial deliveries leave the order open as partly delivered. Proof files are private and only shown after a permission check. See ADR-0010.

## Accounting in one paragraph

Double-entry books in QAR. The till, online payments and refunds, deliveries and collections, stock movements and supplier bills each record a posting event in their own transaction; a Celery task turns it into a balanced journal through dated account mappings, and the event's unique key means a repeated request never posts twice. A failed posting (for example into a closed month) waits on **Automatic postings** with its reason and is retried there; the sale itself is never undone. Posted journals cannot be changed even from SQL (database triggers): mistakes are reversed, and expenses and payments are voided with a reversing journal. Months are closed, reopened or locked for good. Receivables and payables are open items by party and document, which payments settle; reports read posted lines only and include inventory and source reconciliations. Every accounting screen needs an organization-wide grant. See ADR-0011 and `docs/accounting/ACCOUNTING_POLICY.md`.

## Customer credit in one paragraph

Quotations fix their prices, terms and a snapshot of where each price came from; a discount or price the salesperson may not give makes the quotation wait for a manager with `sales.approve`. An accepted quotation converts to a sales order line for line, once. Confirming an order locks the customer's row and checks exposure (posted receivables, invoices still posting and confirmed orders not yet invoiced) against the credit limit, so two orders cannot use the same headroom; a customer on hold is refused. Going over needs `customers.credit_override` in the branch and a reason, and is recorded and audited. Credit limits, terms and holds change only with a reason, keeping a history. Invoices issue the reserved stock and post a receivable with its due date, so statements and ageing come from the ledger. Till sales on account go through the same credit check under the same lock and post a receivable due after the customer's terms; returns of them go back to the account. Credit notes reduce an invoice (never below zero), post against its receivable and take goods back into quarantine at the cost they left with. A daily task emails reminders for overdue invoices, at most weekly. See ADR-0012.

Online orders can be returned once handed over (Phase 9). Staff start a return from the online order, within the store's return window (14 days by default, set on Store settings). A manager authorises it, the warehouse receives the goods into quarantine, someone with stock approval restocks them or marks them damaged, and the refund goes back through the payment provider for no more than was paid. See ADR-0013.

Warranty policies (Phase 9) are set once and assigned to products or categories from a date, so each sale keeps the cover it was sold with. Sign in as the owner, open **Warranty → Policies**, create a 12-month policy and assign it to a category. At the counter, **Warranty** looks a sale up by its number and shows whether each line is covered and until when; a serial-numbered item is claimed by its serial. A manager decides repair, replace or reject (with a reason), and a replacement is issued from stock. See ADR-0014.

Employee records (Phase 9): sign in as `hr.manager` to add employees, move them between branches and approve leave; HR sees personal details but not pay. A branch manager (`doha.manager`) records attendance, plans shifts and asks for leave for their branch only. The `accountant` sets pay terms and works out a month under **Payroll records**, and the owner approves it. Payroll here is a record only: it is not statutory payroll, makes no WPS file and posts nothing to the books. See ADR-0015 and `docs/development/KPI_DEFINITIONS.md`.

Reports and dashboards (Phase 9): **Reports** in the ERP has sales, stock, purchasing, customer and finance dashboards and ten reports with date, branch, warehouse, category and channel filters. Each report can be downloaded as CSV, XLSX or PDF by users with `reports.export`, and every download is audited. Branch managers see their own branches and warehouses; cost and margin need `products.view_cost`. Every figure is defined in `docs/development/KPI_DEFINITIONS.md` (ADR-0016).

## Online store in one paragraph

The storefront lists only products marked **Sell in the online store**, with retail prices and an in stock, low stock or out of stock label, never quantities or other customers' prices. The cart keeps items and quantities on the server and is priced again on every read. Checkout sends back the total the customer saw, so a changed price is refused, and reserves the stock with the same allocation rules as the till. The customer pays on the payment provider's page (a sandbox in development), so card details never reach us. Provider webhooks are signed and stored once, so a repeated event changes nothing. Unpaid orders expire and release their stock. Order, payment and fulfilment status are shown separately to the customer and to staff. See ADR-0009.

## Production

`docker-compose.prod.yml` runs the production stack behind a Caddy reverse proxy with automatic HTTPS. Secrets live in `.env.production` (from `deploy/env.production.example`), and the backend refuses to start with unsafe settings. The runbooks are in `docs/operations/`:

| Document | For |
|---|---|
| `DEPLOYMENT.md` | Server, secrets, HTTPS, first deployment, scheduled jobs |
| `RELEASE_CHECKLIST.md` | Every release, with smoke checks and rollback triggers |
| `BACKUP_AND_RECOVERY.md` | `scripts/backup.sh`, `scripts/restore.sh` (check or replace), drill log |
| `MONITORING_AND_INCIDENTS.md` | `ops_check`, the ops endpoint, Sentry, severities, rollback |
| `SECURITY_REVIEW.md` | Threat model, permission review, findings |
| `PERFORMANCE.md` | Query guards and load test results |
| `DATA_MIGRATION_PLAN.md` | `create_organization`, `import_data`, cut-over |
| `USER_TRAINING_GUIDE.md`, `UAT_PLAN.md` | Training by role; UAT scenarios and go-live sign-off |
| `RELEASE_NOTES.md` | What each release contains |

Useful commands: `make ops-check`, `make verify`, `make backup` and `make restore-check BACKUP=<folder>` (see `make help`).

## Checks

`make check` runs what CI runs:

- Backend: `ruff check`, `ruff format --check`, `mypy`, `pytest` (against real PostgreSQL and Redis)
- Frontend: `eslint`, `tsc --noEmit`, `vitest`
- Browser tests (Playwright) run against the live stack: `DEV_SEED_PASSWORD=... make e2e` after `make seed`. They are not in CI yet. They create documents each run, so reseeding is not needed between runs.
- CI additionally verifies migrations are up to date, that `docs/api/openapi.yaml` matches the code (`make schema` regenerates it) and that the frontend builds.

## Repository layout

```text
backend/            Django project (config/) and domain apps (apps/)
frontend/           Next.js app (src/app, src/components, src/lib)
docs/               Architecture decisions, API schema, development status
.github/workflows/  CI
deploy/             Production proxy config and settings template
scripts/            Backup, restore and load-test scripts
docker-compose.yml  Local development stack
docker-compose.prod.yml  Production stack
```

## Troubleshooting

- **Port already in use:** another PostgreSQL, Redis or dev server is running locally. Stop it or change the host port in `docker-compose.yml`.
- **Backend stays unhealthy:** `docker compose logs backend`. Readiness returns 503 with the failing dependency named.
- **Status page says "Unreachable":** the frontend cannot reach `API_INTERNAL_URL` (`http://backend:8000` inside Compose).
- **Dependencies changed:** run `make up` again. It rebuilds images and recreates the `node_modules` volume (`--renew-anon-volumes`), so new packages are picked up.

## Contributing

Read [`AGENTS.md`](AGENTS.md) before making changes. Work in small, reviewable pull requests, one phase at a time.
