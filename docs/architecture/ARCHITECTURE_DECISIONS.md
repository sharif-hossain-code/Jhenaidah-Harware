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
