# Architecture decision records

Each record has context, decision, alternatives, consequences and date. Change an accepted decision only through a new record that supersedes it, with owner approval.

---

## ADR-0001: Modular monolith

- **Date:** 30 November 2026
- **Status:** Accepted (mandated by the product development document, section 6.2)

**Context.** One solo developer, supported by coding agents, is building ERP, POS and storefront features that share products, stock, prices, customers and accounting. Most important operations (a sale that issues stock, takes payment and posts a journal) must be atomic across those areas.

**Decision.** Deploy one Django project. Each business domain is a Django app under `backend/apps/`. Deploy one Next.js app with separate route groups for ERP, POS and storefront.

**Alternatives.** Microservices (rejected: distributed transactions for stock and money, heavy operational load). Separate Next.js apps per experience (deferred: can be split later if build or deploy needs diverge).

**Consequences.** Cross-domain operations can run in one database transaction. Boundaries are enforced by convention (services and selectors per app) rather than network calls, so code review must watch for apps reaching into each other's models.

---

## ADR-0002: PostgreSQL as the transactional source of truth

- **Date:** 30 November 2026
- **Status:** Accepted (product development document, section 8)

**Context.** Stock and money require constraints, row locking and exact decimal arithmetic.

**Decision.** PostgreSQL 16 is the only system of record. Tests run against real PostgreSQL, not SQLite, so constraints and `SELECT ... FOR UPDATE` behave as in production. Redis holds only cache and Celery broker data, which may be lost.

**Alternatives.** SQLite for tests (rejected: different locking and constraint behaviour would hide concurrency bugs).

**Consequences.** Developers need PostgreSQL locally (Docker Compose provides it). CI runs a PostgreSQL service container.

---

## ADR-0003: Phase 0 toolchain and custom user model

- **Date:** 30 November 2026
- **Status:** Proposed (part of Phase 0 review)

**Context.** The specification requires pinned, stable versions and a custom user model before business migrations.

**Decision.**

- Python 3.13 with **Django 5.2 LTS** (supported until April 2028) instead of Django 6.x, for a longer support window on a business system. DRF 3.18, drf-spectacular 0.30, Celery 5.7.
- **uv** manages Python dependencies, with a committed `uv.lock`.
- **Next.js 16** with React 19, Tailwind CSS 4 and Cache Components (the `create-next-app` defaults for this version). Exact versions are pinned in `package.json` and `package-lock.json`.
- **Custom user model** `accounts.User` (UUID primary key, otherwise Django's `AbstractUser`) is created now. Django cannot switch `AUTH_USER_MODEL` safely after the first migration, so leaving it to Phase 1 would force a database reset or a risky migration. No roles, scoping or login API are included; those remain Phase 1.
- API endpoints deny anonymous access by default (`IsAuthenticated`). Health endpoints opt in to `AllowAny`. The OpenAPI schema and Swagger UI are public only with development settings.

**Alternatives.** Django 6.x (newer, shorter support). pip-tools or Poetry (uv is faster and produces a cross-platform lock file).

**Consequences.** Upgrading Django to 6.x later is a planned, recorded task. Phase 1 builds on `accounts.User` rather than creating it.

---

## ADR-0004: Access model, sessions and the same-origin API proxy

- **Date:** 30 November 2026
- **Status:** Proposed (part of Phase 1 review)

**Context.** Section 4.2 requires granular permissions, roles that differ per branch, organization/branch/warehouse isolation enforced by the backend, and denial by default.

**Decision.**

- *Permissions* are string keys (`branches.manage`, `inventory.adjust`, …) defined in code in `apps/access/catalog.py` and synced to the database by `manage.py seed_access`, which runs on every start.
- *Roles* belong to an organization and bundle permissions. The twelve roles from section 4.1 are created as editable defaults; administrators can change their permissions or add custom roles.
- *Role assignments* give a user a role in one scope: the whole organization, one branch (which also covers the branch's warehouses), or one warehouse. A database check constraint keeps the scope and its target consistent.
- `apps/access/services.py` is the single place that answers "may this user do X here?". A check with no branch or warehouse needs an organization-wide grant. `is_staff` and `is_superuser` grant nothing through the API.
- List endpoints return only rows in the caller's scope. Rows outside it answer 404, not 403, so IDs cannot be probed. IDs in request bodies resolve only inside the caller's organization.
- *Privilege escalation is blocked*: nobody can grant, through a role or an assignment, a permission they do not hold organization-wide. Nobody can manage a user who holds permissions they lack.
- *Authentication* uses Django sessions (HttpOnly cookie, 12-hour sliding expiry, key rotated at login) with CSRF protection, including on anonymous endpoints (login, password reset). Login and password endpoints are rate-limited through Redis.
- *Same-origin proxy*: the browser calls `/api/v1/...` on the Next.js origin, and a route handler forwards it to Django unchanged. Cookies stay first-party and CORS is not needed. The proxy makes no decisions.

**Alternatives.** JWT in browser storage (rejected: exposed to XSS, and revocation is hard). Django's built-in `auth.Permission` model (rejected: permissions are per model, not per branch, and their names are generated). Direct cross-origin calls with CORS (rejected: they need SameSite=None cookies in production).

**Consequences.** Every new endpoint declares `action_permissions` and narrows its queryset through the `scoped_*` selectors. Native mobile apps (out of scope) would need token authentication later.

---

## ADR-0005: One `organizations` app for organization, branches, warehouses and locations

- **Date:** 30 November 2026
- **Status:** Proposed (part of Phase 1 review)

**Context.** Section 6.3 lists `organizations`, `branches` and `warehouses` as separate apps. These four models are small, always change together, and reference each other in every query.

**Decision.** Keep them in one app, `apps.organizations`. Users stay in `apps.accounts`, RBAC in `apps.access` and the audit log in `apps.audit`.

**Consequences.** Fewer cross-app imports and migrations. If warehouse logic grows (for example warehouse-specific settings in Phase 3), it can move to its own app with a migration that only changes the state.

---

## ADR-0006: Catalogue, unit conversions and the pricing engine

- **Date:** 30 November 2026
- **Status:** Proposed (part of Phase 2 review)

**Context.** Section 7 requires variants with unique SKUs, explicit unit conversions that never change historical quantities, and one backend pricing engine covering retail, wholesale, group, customer, branch, quantity-break, promotional and manually overridden prices. Finalized documents must keep their own price snapshot.

**Decision.**

- *Product and variant.* A product is what the customer recognises; a variant is the sellable, stockable item with its own SKU. Products without options have one variant. Stock, barcodes and prices always refer to a variant. Catalogue records are organization-level: reading needs `products.view` in any scope, writing needs an organization-wide grant (`products.create`, `products.update`, `products.archive`, `catalog.manage`).
- *Costs.* Purchase price and standard cost are returned only to users with `products.view_cost`, and cannot be written without it (also in imports).
- *Units.* Each product has one base unit, the unit stock will be counted in. A `UnitConversion` states `1 <unit> = factor × base unit` (factor stored with 6 decimal places). Conversions are never edited or deleted: to change a pack size, deactivate the old conversion and add a new one. Quantities are `Decimal` with 4 places; each unit sets how many decimal places a user may enter (0 for boxes and pieces). `apps.catalog.services` converts and reports whether rounding to 4 places changed the value, so Phase 3 can refuse inexact stock movements. Documents will store the factor they used.
- *Barcode policy.* A barcode is unique within the organization and may name a pack unit, so one scan resolves to exactly one item and unit.
- *Pricing.* `apps.pricing.services.resolve_price` is the only source of prices. Order: a list for the customer, then for the customer's group, then a list of the customer's price type (retail or wholesale; retail for walk-ins), then the variant's reference price; wholesale customers then fall back to retail. Within a step, a branch list beats an organization-wide list, then higher priority, then lower code, so results are deterministic. Lines in the requested unit win over base-unit lines multiplied by the factor; the highest `min_quantity` not above the quantity applies. Validity dates are business-calendar dates (Asia/Qatar), inclusive. Afterwards the cheapest applicable promotion applies if it is lower.
- *Overrides.* A manual price different from the resolved price needs `sales.discount` in the branch; below the variant's minimum price (converted to the sale unit) it also needs `pricing.override_minimum`. Refused overrides answer 403 and write a `pricing.override_rejected` audit event with the resolved, requested and minimum prices.
- *Snapshots.* `resolve_price` returns an immutable `PriceQuote`; `as_snapshot()` gives a JSON-ready copy with every value as a string (price, factor, quantities, list and line ids, currency, date). Sales and quotation lines (Phases 4 and 8) will store this snapshot, so later price or pack-size changes never alter them.
- *Import/export.* CSV and XLSX use one row per SKU. Imports validate every row and save nothing unless all rows are valid; `dry_run` reports without saving. Exports use the list filters and neutralise spreadsheet formulas.

**Alternatives.** Global unit-to-unit conversions (rejected: a box holds 1.44 m² of one tile and 1.08 m² of another). Versioned conversion rows with effective dates (deferred: deactivate-and-replace plus stored factors gives the same guarantee with less machinery). Price rules engine with arbitrary conditions (rejected for now: the ordered list kinds cover section 7.3 and stay explainable to staff).

**Consequences.** Every module that charges money calls `resolve_price` and stores its snapshot. Changing a product's base unit is blocked once conversions or prices exist; Phase 3 will also block it once stock exists. Tax is not modelled yet (Qatar has no VAT today); the snapshot gains a tax field when needed.

## ADR-0007: Stock ledger, weighted average cost and document approvals

- **Date:** 1 December 2026
- **Status:** Proposed (part of Phase 3 review)

**Context.** Section 8 and the Phase 3 criteria require that every stock change is an auditable movement, posted movements are never edited, balances reconcile to movements, concurrent sales and transfers never oversell, partial receipts and transfers work, and stock value can be reproduced from stored data.

**Decision.**

- *Ledger.* `StockMovement` is append-only. Its id (a big integer) is the posting order. The model and queryset refuse save-after-insert, update and delete, and a PostgreSQL trigger (`stock_movement_no_update_delete`) refuses UPDATE and DELETE even from raw SQL. Mistakes are corrected by a reversing movement (`reverse_movement`, allowed once, only for opening-balance and adjustment movements; other documents are corrected by their own counter-document, such as a supplier return).
- *Balances.* `StockBalance` holds one row per location, item and lot, with four buckets: on hand, reserved, quarantine and damaged. Database checks keep every bucket at or above zero and reserved at or below on hand, so negative stock is impossible even if code is wrong. Balances are a cache of the ledger: `reconcile()` and `manage.py check_stock_ledger` rebuild them from movements and report any difference.
- *One posting service.* All documents post through `apps.inventory.services.post_movements`. In one transaction it validates each line (stocked product, at most 4 decimal places, lot and serial rules), creates missing balance rows, then locks the affected balance rows and item cost rows with `SELECT … FOR UPDATE` in id order. Locking in a fixed order prevents deadlocks; locking before checking availability prevents overselling. A shortage answers 409 (`insufficient_stock`).
- *Costing.* Weighted average cost per item across the organization (`VariantCost`: quantity and value). Receipts add their value; issues take quantity × current average, and the last unit out takes whatever value remains, so value never drifts from zero by rounding. Every movement stores its unit cost and value, so valuation is the sum of posted movement values and can be rebuilt. Goods receipts value stock at net price × exchange rate plus a share of freight by line value (the last line takes the remainder). Stock in transit stays out of valuation until received; the transfer stores the cost it left with.
- *Lots and serials.* A product is tracked by none, lot or serial; tracking and base unit cannot change once stock has moved. Serial items move in whole units and each serial has one current location.
- *Documents and approvals.* Transfers (draft → approved → dispatched → partially received → received), adjustments (draft → waiting for approval → posted or rejected), stocktakes (snapshot, count, post the difference), purchase requests, purchase orders, goods receipts, supplier invoices and supplier returns. Each state change is a service in `documents.py` or `apps.purchasing.services` that locks the document row first. The person who created an adjustment, purchase request, large purchase order or supplier invoice with differences cannot approve it (`self_approval`). Purchase orders at or under the organization's approval limit (default 5,000 QAR) are approved on submission.
- *Three-way match.* A supplier invoice line may not bill more than was received, and its price must be within the tolerance (default 2%) of the order price; otherwise it waits for a second person. The same supplier bill number cannot be entered twice.
- *Numbers.* Document numbers (`TRF-`, `ADJ-`, `STK-`, `PR-`, `PO-`, `GRN-`, `SINV-`, `RTN-`) come from a locked per-organization counter, so they are gap-free within a committed transaction and never duplicated.

**Alternatives.** FIFO costing (rejected for now: section 8 asks for weighted average, and FIFO layers add a table per receipt). Balances computed on every read from the ledger (rejected: too slow for POS; the cached balance is checked against the ledger instead). Optimistic locking with retries (rejected: row locks are simpler to reason about and PostgreSQL handles the expected volume). Allowing negative stock with later correction (rejected by the acceptance criteria).

**Consequences.** Sales (Phase 4) and fulfilment (Phase 6) post through `post_movements` and reserve through `reserve()`. Accounting (Phase 7) can read movement values to post inventory journals. Recalculating history after a back-dated receipt is not supported: movements are valued when posted.
