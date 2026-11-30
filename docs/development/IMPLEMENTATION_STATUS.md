# Implementation status

Last updated: 30 November 2026 (Phase 2)

Legend: **Implemented** = code exists and its tests pass. **Planned** = not started.

## Phases

| Phase | Name | Status |
|---|---|---|
| 0 | Repository and engineering foundation | **Implemented, awaiting owner approval** |
| 1 | Identity, organization and access control | **Implemented, awaiting owner approval** |
| 2 | Product catalogue, units and pricing | **Implemented, awaiting owner approval** |
| 3 | Inventory, suppliers and procurement | Planned |
| 4 | Sales foundation and physical POS | Planned |
| 5 | E-commerce storefront and online checkout | Planned |
| 6 | Order fulfilment and delivery | Planned |
| 7 | Accounting and financial control | Planned |
| 8 | Customer accounts, CRM and credit | Planned |
| 9 | Returns, warranty, HR and analytics | Planned |
| 10 | Production readiness and launch | Planned |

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
- Price snapshots are produced by the pricing engine but not yet stored anywhere. Sales lines (Phase 4) and quotations (Phase 8) will store them.
- Tax is not modelled (Qatar has no VAT today).
- Changing a product's base unit is blocked once it has conversions or prices. Phase 3 will also block it once it has stock.
- Branch-scoped users cannot yet manage staff in their own branch. User and role administration needs an organization-wide grant.
- Playwright tests are not in CI yet (they need the full stack).
- No account lockout beyond rate limiting (10 login attempts per minute per client IP).
- Password-reset email uses the console backend until an email provider is configured.
- `docker-compose.prod.yml`, Nginx and production deployment docs are Phase 10 work.
- Django's own post-response 4xx log lines show `request_id` as `-`.
