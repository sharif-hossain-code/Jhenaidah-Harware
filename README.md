# Jhenaidah Building Materials & Hardware Platform

One integrated platform (ERP, POS and online store) for a multi-branch building materials and hardware business in Qatar.

The full product specification is in [`Jhenaidah_Building_Materials_Product_Development_Document.md`](Jhenaidah_Building_Materials_Product_Development_Document.md). Current progress is tracked in [`docs/development/IMPLEMENTATION_STATUS.md`](docs/development/IMPLEMENTATION_STATUS.md).

> **Status:** Phase 0 (engineering foundation). No business modules exist yet.

## Stack

| Layer | Technology |
|---|---|
| API | Python 3.13, Django 5.2 LTS, Django REST Framework, drf-spectacular |
| Background jobs | Celery with Redis as broker |
| Database | PostgreSQL 16 |
| Web | Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS 4 |
| Tooling | uv, Ruff, mypy, pytest, ESLint, Vitest, Docker Compose, GitHub Actions |

Architecture: a modular monolith. One Django project with domain apps under `backend/apps/`, one Next.js app for ERP, POS and storefront. See [`docs/architecture/ARCHITECTURE_DECISIONS.md`](docs/architecture/ARCHITECTURE_DECISIONS.md).

## Quick start (Docker)

Requirements: Docker with Compose v2.

```bash
cp .env.example .env        # optional; Compose has working dev defaults
make up                     # or: docker compose up --build -d
make ps                     # every service should report (healthy)
make smoke                  # API readiness + Celery round trip
```

| URL | What |
|---|---|
| http://localhost:3000 | Web app |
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

## Checks

`make check` runs what CI runs:

- Backend: `ruff check`, `ruff format --check`, `mypy`, `pytest` (against real PostgreSQL and Redis)
- Frontend: `eslint`, `tsc --noEmit`, `vitest`
- CI additionally verifies migrations are up to date, that `docs/api/openapi.yaml` matches the code (`make schema` regenerates it) and that the frontend builds.

## Repository layout

```text
backend/            Django project (config/) and domain apps (apps/)
frontend/           Next.js app (src/app, src/components, src/lib)
docs/               Architecture decisions, API schema, development status
.github/workflows/  CI
docker-compose.yml  Local development stack
```

## Troubleshooting

- **Port already in use:** another PostgreSQL, Redis or dev server is running locally. Stop it or change the host port in `docker-compose.yml`.
- **Backend stays unhealthy:** `docker compose logs backend`. Readiness returns 503 with the failing dependency named.
- **Status page says "Unreachable":** the frontend cannot reach `API_INTERNAL_URL` (`http://backend:8000` inside Compose).
- **Dependencies changed:** rebuild with `make up` (images are rebuilt with `--build`).

## Contributing

Read [`AGENTS.md`](AGENTS.md) before making changes. Work in small, reviewable pull requests, one phase at a time.
