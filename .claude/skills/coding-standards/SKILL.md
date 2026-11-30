---
name: coding-standards
description: Coding standards for writing backend (Django 5.2, DRF, Celery, PostgreSQL) or frontend (Next.js 16, TypeScript) code in the Jhenaidah repo. Use when adding models, services, endpoints, tasks, migrations, components or tests, so new code follows the project's layout and hard rules.
---

# Coding standards for Jhenaidah

Read first: `AGENTS.md`, `docs/development/IMPLEMENTATION_STATUS.md` (which phase is active), and the ADRs in `docs/architecture/ARCHITECTURE_DECISIONS.md`. Implement only the approved phase and task. Inspect the code you are changing; do not assume its structure.

## Non-negotiables

- Money and quantities: `Decimal` and `DecimalField`, never `float`. Every monetary row stores a currency code (default `QAR`). Round explicitly with a documented `ROUND_HALF_UP` (or the rule the spec states) at defined points only.
- Timestamps: `DateTimeField` stored in UTC (`USE_TZ = True`). Convert to `BUSINESS_TIME_ZONE` (Asia/Qatar) only for display and reports.
- Business rules and permission checks live in the backend. The frontend never computes authoritative prices, stock or access.
- Posted stock movements and journals are immutable. Correct them with reversing entries, never `update()` or `delete()`.
- No new infrastructure, services or major dependencies without an ADR (modular monolith, ADR-0001).

## Backend layout (`backend/apps/<domain>/`)

```
models.py      # data + constraints; no business workflows
services.py    # writes: one function per use case, transactional
selectors.py   # reads: scoped querysets
serializers.py # input validation and output shape only
views.py       # thin: auth, parse, call service/selector, respond
tasks.py       # Celery tasks calling services
tests/         # test_<thing>.py
```

- Apps talk to each other through the other app's `services`/`selectors`, never by importing its models to write to them.
- Services take explicit arguments (`actor`, `organization`, ...) and are keyword-only: `def receive_stock(*, actor, warehouse, lines) -> Receipt:`.
- Wrap multi-row writes in `transaction.atomic()`. For stock, balances and credit limits, lock with `select_for_update()` in a consistent order (e.g. by primary key) to avoid deadlocks.
- Sensitive create/post operations accept an idempotency key and enforce it with a unique constraint.

## Models and migrations

- UUID primary keys for business entities (`id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)`), as `accounts.User` does.
- Organization-scoped models have an `organization` foreign key; branch/warehouse scoping where relevant.
- Put invariants in the database: `UniqueConstraint` (org + SKU, org + doc type + number, provider + webhook event id) and `CheckConstraint` (quantity ≥ 0 where required, balanced totals).
- `on_delete=PROTECT` for anything financial, stock or transactional. Archive with a flag instead of deleting.
- Index the fields you filter and join on.
- One logical change per migration. Never edit an applied migration. Data migrations must be reversible or say why not.
- Update `docs/database/` when the schema changes.

## API (DRF)

- Every endpoint lives under `/api/v1/`. Default permission is `IsAuthenticated`; `AllowAny` needs a written reason in the view docstring.
- Querysets are scoped to the user's organization and authorized branches. Never trust an organization, branch or customer ID from the request without checking it.
- Errors use the shared shape from `apps.core.exceptions` (`{"error": {code, message, details, request_id}}`). Raise DRF exceptions; do not hand-build error responses.
- Paginate list endpoints. Use correct status codes (201 create, 204 no body, 409 conflict, 422 only if the project adopts it).
- Annotate views for drf-spectacular and run `make schema` after any endpoint change; commit `docs/api/openapi.yaml`.

## Celery

- Tasks are thin and idempotent: pass IDs, not model instances; re-running must be safe.
- Call tasks after commit: `transaction.on_commit(lambda: task.delay(obj_id))`.
- Set `autoretry_for`, `retry_backoff` and a max retry count for I/O tasks. Never retry a non-idempotent financial post blindly.
- Redis may lose data (ADR-0002). Anything that must survive is in PostgreSQL.

## Logging

- Use the configured JSON logger with `get_request_id()` in context. Log events, not personal data. Never log passwords, tokens, card data or full request bodies.

## Python style

- Python 3.13 runtime, code compatible with 3.12 (Ruff target). Ruff line length 100, rules in `pyproject.toml`; mypy with django-stubs. Type every public function.
- Prefer clear names over comments; comment the *why* of business rules and cite the spec section.

## Frontend (`frontend/`)

- Next.js 16 App Router with Cache Components. Check `node_modules/next/dist/docs/` before using framework APIs.
- Server components by default; add `"use client"` only for interactivity.
- Server-side API calls use `getServerApiBaseUrl()` from `src/lib/config.ts`. Put fetch logic in `src/lib/`, typed with a discriminated result (see `src/lib/health.ts`), not inline in components.
- TypeScript strict; no `any` without a comment. Keep money as strings or a decimal library, not `number` arithmetic.
- Components go in `src/components/<area>/`, with a colocated `*.test.tsx`.
- Follow the `ui-ux-design` skill for anything visual.

## Tests

- Backend: pytest + pytest-django against real PostgreSQL (ADR-0002, no SQLite). Every endpoint has an allowed and a denied test. Stock and money logic gets unit tests with edge cases (zero, rounding, unit conversion) and, where relevant, a concurrency test.
- Frontend: Vitest + Testing Library; test behavior through roles and labels, not class names.
- Every bug fix adds a regression test where practical.

## Done means

```bash
make backend-check   # ruff, format, mypy, pytest
make frontend-check  # eslint, tsc, vitest
make schema          # if the API changed
```

Report the real command output. Update `docs/development/IMPLEMENTATION_STATUS.md`. Walk through product document section 16 (definition of done).
