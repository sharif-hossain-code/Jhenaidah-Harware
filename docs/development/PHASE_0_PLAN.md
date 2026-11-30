# Phase 0 assessment and plan

This answers section 20 of the product development document ("First instruction to the coding agent").

## 1. Repository assessment (before Phase 0)

The repository contained two commits: an empty `README.md` and the product development document. There was no code, no dependency manifest, no CI and no issues or pull requests.

## 2. Technology and dependency assessment

Nothing existed to keep or migrate, so the required stack from section 6.1 was adopted as-is. Version choices are recorded in ADR-0003. Frontend libraries that are only needed by real screens (shadcn/ui, TanStack Query/Table, React Hook Form, Zod, Recharts, Playwright) are deferred until the first screen that uses them, so the foundation does not carry unused dependencies.

## 3. Folder structure

Follows section 6.4, trimmed to what exists:

```text
.
├── AGENTS.md, README.md, Makefile, docker-compose.yml, .env.example
├── .github/workflows/ci.yml
├── backend/
│   ├── Dockerfile, pyproject.toml, uv.lock, manage.py
│   ├── config/            settings/{base,dev,test,prod}.py, urls, celery, wsgi, asgi
│   ├── apps/core/         health checks, request IDs, logging, error format, smoke task
│   ├── apps/accounts/     custom user model only (ADR-0003)
│   └── tests/             cross-app tests (empty for now)
├── frontend/
│   ├── Dockerfile, package.json, next.config.ts, vitest.config.mts
│   └── src/{app,components,lib}
└── docs/{architecture,api,development}
```

## 4. Service diagram

```mermaid
flowchart LR
    Browser -->|:3000| Frontend[Next.js]
    Browser -->|:8000 /api/v1| Backend[Django API]
    Frontend -->|API_INTERNAL_URL| Backend
    Backend --> DB[(PostgreSQL 16)]
    Backend --> Redis[(Redis 7)]
    Redis --> Worker[Celery worker]
    Worker --> DB
```

## 5. Docker services

| Service | Image | Health check | Persistence |
|---|---|---|---|
| db | postgres:16-alpine | `pg_isready` | `postgres_data` volume |
| redis | redis:7-alpine (AOF on) | `redis-cli ping` | `redis_data` volume |
| backend | `backend/Dockerfile` target `dev` | `GET /api/v1/health/ready/` | source bind mount |
| worker | same image | `celery inspect ping` | none |
| frontend | `frontend/Dockerfile` target `dev` | `GET /` | source bind mount |

All services use `restart: unless-stopped`. Host ports bind to `127.0.0.1` only. Both Dockerfiles also have a `prod` target (gunicorn; Next.js standalone server) running as a non-root user.

## 6. Environment variables

Documented with placeholders in [`.env.example`](../../.env.example). Required by the backend: `DJANGO_SECRET_KEY`, `DATABASE_URL`, `REDIS_URL`. Everything else has a safe default.

## 7. Implementation plan (as delivered)

1. Backend project, settings split, custom user model.
2. Core app: request ID middleware, JSON logging filter, error format, liveness and readiness endpoints, Celery app and `core.ping` smoke task.
3. OpenAPI schema with drf-spectacular, committed to `docs/api/openapi.yaml`.
4. Frontend app with brand tokens and a `/status` page that checks the API at request time.
5. Dockerfiles, Compose stack, Makefile.
6. CI workflow.
7. Documentation.

## 8. Test plan and acceptance checklist

| Acceptance criterion (section 13, Phase 0) | How it is verified |
|---|---|
| New developer can start the project with documented commands | README quick start: `make up`, `make ps`, `make smoke` |
| Services have health checks and restart behaviour | Compose `healthcheck` and `restart` on every service; `make ps` shows `healthy` |
| No secrets committed | `.env` ignored; `.env.example` has placeholders; settings read secrets from the environment only |
| Backend and frontend checks pass | `make check`; CI jobs |
| Database data persists across restarts | Named volumes; verified by writing a row, restarting `db` and reading it back |
| CI passes on a clean checkout | First CI run on the Phase 0 pull request |

Automated tests in this phase cover: liveness, readiness against real PostgreSQL and Redis, readiness returning 503 without leaking internals, request ID generation, propagation and rejection of malformed IDs, the error response format, staff-only schema access, the Celery task, the custom user model, and the frontend readiness parsing and status rendering.
