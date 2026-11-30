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
