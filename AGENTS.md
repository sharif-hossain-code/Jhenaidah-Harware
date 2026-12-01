# Instructions for coding agents and contributors

The product specification is [`Jhenaidah_Building_Materials_Product_Development_Document.md`](Jhenaidah_Building_Materials_Product_Development_Document.md). It is the source of truth. Section 1.1 (agent instructions), section 16 (definition of done) and section 18 (task protocol) apply to every change.

## Before starting a task

1. Read `docs/development/IMPLEMENTATION_STATUS.md` to see which phase is active and what exists.
2. Read the relevant ADRs in `docs/architecture/ARCHITECTURE_DECISIONS.md`.
3. Inspect the code you are about to change. Do not assume structure.
4. Implement only the approved phase and task. Phases need explicit owner approval at each gate.

## Hard rules

- Money and quantities: `Decimal` / `DecimalField`, never floats. Store an explicit currency code.
- Timestamps are stored in UTC. `BUSINESS_TIME_ZONE` (Asia/Qatar) is for display and reporting.
- Business rules and permission checks live in the backend. The frontend never decides prices, stock or access.
- The DRF default permission is `IsAuthenticated`. Any public endpoint must opt in explicitly and be justified.
- Posted stock movements and accounting journals are immutable; correct them with reversing entries.
- No microservices, Kubernetes or new infrastructure without an approved ADR.
- Never commit secrets. `.env` is git-ignored; `.env.example` holds placeholders only.
- Never claim a test passed unless it ran. Report the commands and their real output.

## Backend conventions (`backend/`)

- Domain apps live in `backend/apps/<name>/`. Create an app only when the current phase needs it.
- Keep views thin. Simple single-row CRUD may stay in the viewset; any multi-step business operation (stock, money, approvals) goes in `services.py`, reusable reads in `selectors.py`.
- Every protected view sets `permission_classes = [IsAuthenticated, ActionPermission]` and an `action_permissions` map; unmapped actions are denied. Querysets go through `apps.access.services.scoped_branches` / `scoped_warehouses` (or filter by `current_org_id`), and writes check the target with `require_scope`. New permission keys go in `apps/access/catalog.py`.
- Sensitive actions call `apps.audit.services.record_event`. Never put passwords, tokens or payment data in audit metadata.
- Every new endpoint goes under `/api/v1/`, has tests for allowed and denied access, and appears in the OpenAPI schema. Regenerate it with `make schema`.
- Errors use the shared format from `apps.core.exceptions`.
- Use the `X-Request-ID` correlation ID (`apps.core.request_context.get_request_id()`) in logs and audit records.

## Frontend conventions (`frontend/`)

- Next.js 16 with Cache Components. Its APIs differ from older Next.js versions; read `frontend/AGENTS.md` and the bundled docs in `frontend/node_modules/next/dist/docs/` before writing framework code.
- The browser calls the API through the same-origin proxy (`src/app/api/[...path]/route.ts`) using `api()` from `src/lib/api.ts`, which adds the CSRF header. Server components use `getServerApiBaseUrl()` from `src/lib/config.ts`.
- `src/lib/permissions.ts` decides only what to show. Never rely on it for security.
- Use the brand tokens in `src/app/globals.css` (navy, blue, gold, background, foreground) instead of ad hoc colors.

## Checks to run before opening a PR

```bash
make backend-check     # ruff, ruff format, mypy, pytest (needs Postgres + Redis)
make frontend-check    # eslint, tsc, vitest
make schema            # if API endpoints changed
```

Then update `docs/development/IMPLEMENTATION_STATUS.md`.
