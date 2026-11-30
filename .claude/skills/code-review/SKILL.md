---
name: code-review
description: Review a diff, branch or pull request in the Jhenaidah repo for correctness, data integrity, project conventions and tests. Use when asked to review code, check a PR before merge, or self-review your own change before opening a PR.
---

# Code review for Jhenaidah

Goal: find real defects, ranked by impact, with a concrete failure scenario for each. Do not pad the review with style nits that Ruff, mypy, ESLint or tsc already catch.

## 1. Get context

1. Read the diff in full (`git diff main...HEAD`, or the PR files).
2. Find the phase and task it implements in `docs/development/IMPLEMENTATION_STATUS.md` and the product document. Flag work outside the approved phase.
3. Open the surrounding code for anything the diff calls or changes; do not review hunks in isolation.

## 2. Check, in this order

**Data integrity (highest stakes: stock and money)**
- Money or quantity handled as `float`, `FloatField`, JS `number` arithmetic or unrounded division.
- Missing currency code on a monetary record.
- Multi-step writes not inside `transaction.atomic()`; stock/balance/credit checks done without `select_for_update()` (race → overselling, negative stock, credit limit bypass).
- Edits or deletes of posted movements or journals instead of reversing entries.
- Missing idempotency on payment, webhook, refund or posting endpoints (duplicate request → duplicate money).
- `on_delete=CASCADE` reaching financial or stock history.
- Invariants enforced only in Python where a DB constraint is possible.

**Authorization and scoping**
- New endpoint without permission checks, or with `AllowAny` not justified.
- Querysets not filtered by organization/branch; IDs from the request used without verifying the user may access them (IDOR).
- Permission logic in the frontend only.
- Missing denied-access test.

**Architecture and conventions**
- Business logic in views, serializers or models instead of `services.py`/`selectors.py`.
- One app writing another app's models directly.
- Endpoint outside `/api/v1/`, custom error bodies instead of `apps.core.exceptions`, schema not regenerated (`docs/api/openapi.yaml` stale).
- Celery task that is not idempotent, receives model instances, or is queued before commit.
- New infrastructure or heavy dependency without an ADR.
- Migrations: edited after apply, irreversible without reason, missing indexes on new filter fields, a non-null column added to a large table without a default/backfill plan.

**Correctness**
- Off-by-one, wrong rounding point, timezone mistakes (naive datetimes, local time stored), unit-of-measure conversion errors.
- Unhandled `None`/empty cases, swallowed exceptions, retries that repeat side effects.
- N+1 queries in list endpoints (look for loops over querysets touching relations without `select_related`/`prefetch_related`).

**Frontend**
- Hard-coded colors or `left/right` spacing instead of tokens and logical properties.
- Missing loading/empty/error states, unlabeled inputs, color-only status, broken keyboard access.
- Next.js APIs used the pre-16 way (check `node_modules/next/dist/docs/`).
- Secrets or server-only URLs exposed to the client bundle (`NEXT_PUBLIC_*`).

**Tests and docs**
- New behavior without tests; bug fix without a regression test; tests against SQLite or heavy mocks of the database.
- Tests that assert implementation details rather than behavior.
- `IMPLEMENTATION_STATUS.md`, ADRs or `docs/database/` not updated when they should be.

For anything security-sensitive (auth, payments, uploads, webhooks, public endpoints), also run the `security-review` skill.

## 3. Verify before reporting

For each candidate finding, re-read the code path and confirm it is reachable. If you can, run the relevant checks (`make backend-check`, `make frontend-check`) or a targeted test, and say what you ran. Drop findings you cannot support.

## 4. Report

Order by severity:

- **Blocker**: data loss, money/stock error, security hole, broken build.
- **Should fix**: convention breach that will cause bugs, missing tests for risky code.
- **Nit**: optional; keep to a few.

For each: `file:line`, what is wrong, a concrete scenario (inputs → wrong result), and the suggested fix. End with a one-line verdict: approve, approve with fixes, or request changes. If nothing survived verification, say so plainly.
