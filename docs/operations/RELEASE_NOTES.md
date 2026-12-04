# Release notes

## v1.0.0: first production release (candidate)

**Status:** release candidate. It is ready for staging and user acceptance testing. Go-live needs:

- the owner's approval (the Phase 10 gate);
- the accountant's validation of the accounting policy (Phase 7 gate);
- the open items below.

### What is in it

Everything from Phases 0 to 9:

- **Organization and access:** branches, warehouses and locations; staff logins; roles with organization, branch and warehouse scope; an append-only audit log.
- **Catalogue:** products, variants, units and conversions, barcodes, prices, price lists and promotions, and import and export.
- **Inventory:** an append-only stock ledger with weighted average cost, lots and serials, transfers, adjustments, stocktakes, reservations, reorder levels and quarantine.
- **Purchasing:** suppliers, purchase requests and orders with approvals, goods receipts with landed cost, supplier invoices with three-way match, and supplier returns.
- **Till:** registers and sessions, barcode sale, split payments, discounts and refunds with manager approval at the till, receipts, returns and cash-up.
- **Online shop (English and Arabic):** catalogue, cart, checkout with a sandbox payment provider, customer accounts, order tracking, emails, pickup and delivery.
- **Fulfilment and delivery:** pick lists, zones and slots, drivers and vehicles, proof of delivery, cash on delivery.
- **Accounting:** double-entry books in QAR, automatic postings, manual journals, expenses and payments, receivables and payables, closing periods, financial statements and reconciliations.
- **Trade customers:** customer accounts with credit limits, quotations, sales orders, invoices, statements, ageing and reminders.
- **After-sales and HR:** returns with inspection, warranty claims, employee records, attendance, leave and payroll records (not statutory).
- **Reports and analytics:** reports and dashboards with CSV, XLSX and PDF export.

### New in Phase 10 (production readiness)

- **Production stack** (`docker-compose.prod.yml`): Caddy reverse proxy with automatic HTTPS, gunicorn, a separate worker and single scheduler, a migrate step before each start, and no published database or Redis ports.
- **Safe configuration:** the backend refuses to start with a weak secret key, missing allowed hosts or an unprotected sandbox payment provider. `check --deploy` passes. Security headers are on every page, including a content security policy.
- **Monitoring:**
  - `ops_check`: database, Redis, worker heartbeat, postings, emails and backup age, with email alerts;
  - a token-protected `/api/v1/health/ops/` for an uptime monitor;
  - optional Sentry error reporting with personal data stripped.
- **Job retries:** customer emails retry after 1, 2 and 4 minutes before being marked failed. Overdue reminders run at 08:00 Qatar time.
- **Backups:** `scripts/backup.sh` (database, private files, manifest, checksums, retention, off-site copy) and `scripts/restore.sh check|replace`. Demonstrated, including a refused damaged backup.
- **Checks:** `verify_integrity` covers migrations, the stock ledger, balanced journals and the inventory reconciliation.
- **Go-live tools:**
  - `create_organization` for a new database;
  - `import_data` for customers, suppliers and opening stock, all or nothing and audited.
- **Tests:**
  - a permission review across every API endpoint;
  - query-count guards on busy lists and reports;
  - the section 14 business scenario end to end;
  - a load test script.
- **Runbooks:** deployment, release checklist, backup and recovery, monitoring and incidents, security review, performance, data migration, user training and the UAT plan with sign-off.

### Fixes

- Receiving a purchase order without a freight amount no longer fails.
- These now run a fixed number of queries instead of one or more per item:
  - the shop's product list;
  - the stock valuation and low-stock reports;
  - the stock dashboard.

### Upgrade notes

- **Migrations:** none in Phase 10.
- **New settings** (all optional; see `deploy/env.production.example`):
  - `SENTRY_DSN`, `SENTRY_ENVIRONMENT`, `SENTRY_TRACES_SAMPLE_RATE`;
  - `OPS_CHECK_TOKEN`, `OPS_ALERT_EMAILS`;
  - `BACKUP_DIR`;
  - `APP_RELEASE`;
  - `DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS`, `DJANGO_SECURE_HSTS_PRELOAD`.
- **Changed default:** production now defaults to `SECURE_HSTS_SECONDS=31536000`. Set `DJANGO_SECURE_HSTS_SECONDS=300` for the first week on a new domain.
- **New dependency:** `sentry-sdk` (backend).

### Known limitations and open items

- **No real payment provider.** The shop takes sandbox payments only, so online card payments wait for the owner's choice of provider.
- **Till hardware test on hold** (receipt printer, drawer, scanner) at the owner's request.
- **Payroll** is a record only: not statutory, no WPS file, not posted to the ledger.
- **Accounting policy** needs the accountant's validation before production use.
- **No two-factor sign-in yet.** It is recommended for organization-wide staff before go-live.
- **Not done yet:**
  - production server, domain and email provider (owner's choice);
  - UAT;
  - the release and rollback rehearsal on staging;
  - a load test on the real server.
- The ERP and till are English only; the Arabic shop text needs a native review.
- Shop accounts have no password reset yet.
