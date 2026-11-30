# Implementation status

Last updated: 30 November 2026

Legend: **Implemented** = code exists and its tests pass. **Planned** = not started.

## Phases

| Phase | Name | Status |
|---|---|---|
| 0 | Repository and engineering foundation | **Implemented, awaiting owner approval** |
| 1 | Identity, organization and access control | **Implemented, awaiting owner approval** |
| 2 | Product catalogue, units and pricing | Planned |
| 3 | Inventory, suppliers and procurement | Planned |
| 4 | Sales foundation and physical POS | Planned |
| 5 | E-commerce storefront and online checkout | Planned |
| 6 | Order fulfilment and delivery | Planned |
| 7 | Accounting and financial control | Planned |
| 8 | Customer accounts, CRM and credit | Planned |
| 9 | Returns, warranty, HR and analytics | Planned |
| 10 | Production readiness and launch | Planned |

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

## Verification log (30 November 2026, Linux, Docker 29)

- Backend `pytest`: 78 passed (real PostgreSQL 16; locmem cache for throttling).
- `ruff check`, `ruff format --check`, `mypy`, `makemigrations --check`, OpenAPI schema validation: clean.
- Frontend `eslint`, `tsc --noEmit`: clean. `vitest`: 13 passed. `next build`: succeeded.
- Playwright: 4 browser tests passed against the Docker Compose stack after `make seed`. They cover a wrong password, the owner seeing everything, a branch manager limited to one branch (including direct API calls answering 403), and sign-out.
- Manual click-through as owner: created a branch, a user and a branch-scoped Cashier assignment, edited a role, viewed locations and the audit log, and changed a password. There were no browser console errors and no horizontal scrolling at 390 px width.
- All five Compose services were healthy. `make smoke` passed.

## Known limitations

- Arabic/RTL interface is not built yet. Arabic names are stored and shown right-to-left in tables.
- Branch-scoped users cannot yet manage staff in their own branch. User and role administration needs an organization-wide grant.
- Playwright tests are not in CI yet (they need the full stack).
- No account lockout beyond rate limiting (10 login attempts per minute per client IP).
- Password-reset email uses the console backend until an email provider is configured.
- `docker-compose.prod.yml`, Nginx and production deployment docs are Phase 10 work.
- Django's own post-response 4xx log lines show `request_id` as `-`.
