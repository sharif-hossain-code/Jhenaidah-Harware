# Implementation status

Last updated: 30 November 2026

Legend: **Implemented** = code exists and its tests pass. **Planned** = not started.

## Phases

| Phase | Name | Status |
|---|---|---|
| 0 | Repository and engineering foundation | **Implemented, awaiting owner approval** |
| 1 | Identity, organization and access control | Planned (blocked on Phase 0 approval) |
| 2 | Product catalogue, units and pricing | Planned |
| 3 | Inventory, suppliers and procurement | Planned |
| 4 | Sales foundation and physical POS | Planned |
| 5 | E-commerce storefront and online checkout | Planned |
| 6 | Order fulfilment and delivery | Planned |
| 7 | Accounting and financial control | Planned |
| 8 | Customer accounts, CRM and credit | Planned |
| 9 | Returns, warranty, HR and analytics | Planned |
| 10 | Production readiness and launch | Planned |

## Phase 0 checklist

| # | Task | Status | Evidence |
|---|---|---|---|
| 1 | Inspect repository and report state | Done | `docs/development/PHASE_0_PLAN.md` |
| 2 | `.gitignore`, `AGENTS.md`, README | Done | repository root |
| 3 | Django backend and Next.js frontend | Done | `backend/`, `frontend/`; custom user model `accounts.User` added early (ADR-0003) |
| 4 | PostgreSQL and Redis in Docker Compose | Done | `docker-compose.yml` |
| 5 | Celery worker and health checks | Done | `config/celery.py`, `core.ping`, `celery_smoke_test` command, worker healthcheck |
| 6 | Environment-based settings, `.env.example` | Done | `config/settings/{base,dev,test,prod}.py` |
| 7 | Structured logging and request IDs | Done | `apps/core/middleware.py`, `apps/core/logging.py` (JSON logs by default) |
| 8 | Lint, type-check and test commands | Done | `Makefile` (`backend-check`, `frontend-check`) |
| 9 | Basic CI workflow | Done, first run happens on the PR | `.github/workflows/ci.yml` |
| 10 | API schema generation | Done | `/api/v1/schema/`, `docs/api/openapi.yaml`, CI drift check |
| 11 | Health endpoint and frontend status page | Done | `/api/v1/health/`, `/api/v1/health/ready/`, `/status` |
| 12 | Startup, migrations, tests, troubleshooting docs | Done | `README.md` |

## Verification log (30 November 2026, Linux, Docker 29)

- `pytest`: 15 passed (real PostgreSQL 16 and Redis).
- `ruff check`, `ruff format --check`, `mypy`: clean.
- `eslint`, `tsc --noEmit`: clean. `vitest`: 7 passed. `next build`: succeeded.
- `docker compose up`: db, redis, backend, worker and frontend all reported `healthy`.
- `python manage.py celery_smoke_test` inside the stack: worker answered `pong`.
- `/status` page rendered "Operational" with PostgreSQL and Redis OK.
- Data persisted across a `db` container restart (row written, container restarted, row read back).
- Production images (`prod` targets) built and served: gunicorn readiness returned 200; the Next.js standalone server rendered `/status`.
- `manage.py check --deploy` with production settings: only warnings caused by the placeholder secret and empty `ALLOWED_HOSTS` used for the check.

## Known limitations

- `docker-compose.prod.yml`, Nginx and production deployment docs are not written yet (Phase 10 scope; the Dockerfiles already have `prod` targets).
- shadcn/ui, TanStack Query/Table, React Hook Form, Zod, Recharts and Playwright are not installed yet. They will be added with the first screens that need them (Phase 1), to avoid unused dependencies.
- Arabic/RTL routing is not built yet. The Arabic font is loaded and `LANGUAGES` includes Arabic.
- Log lines written by Django after the response leaves the middleware (for example `django.request` 4xx warnings) show `request_id` as `-`.
- `accounts.User` has no roles, scoping or login API yet; that is Phase 1.
- CI has not run yet; its first run is on the Phase 0 pull request.
