---
name: security-review
description: Security review for the Jhenaidah Django/DRF API, Celery workers, Next.js frontend and Docker setup. Use when a change touches authentication, permissions, organization/branch scoping, payments, refunds, webhooks, file uploads, public storefront endpoints, financial posting, secrets, settings or deployment config.
---

# Security review for Jhenaidah

Source of truth: product document sections 4.2 (authorization) and 11 (security, privacy and audit). This is a multi-branch business system handling money, stock and customer data in Qatar, so the main risks are broken access control between organizations/branches, financial manipulation and data leakage.

## 1. Scope it

List what the change exposes: new endpoints (and whether public), new inputs (body, query, headers, files, webhooks), new data stored, new settings or env vars, new dependencies. Review only what is reachable from those.

## 2. Threats to check

**Access control (most likely bug class)**
- Every endpoint: `IsAuthenticated` by default plus the specific permission key (e.g. `inventory.adjust`, `sales.refund`). `AllowAny` only for health, storefront browsing and verified webhooks.
- Every queryset filtered by the caller's organization and authorized branches/warehouses. Test: user from Branch A requests Branch B's object by UUID → must get 404/403 (spec scenario 1).
- IDs in the request body (organization, branch, customer, employee, price list) re-validated against the user's scope. UUIDs are not secret.
- Serializers do not accept fields the user must not set (`organization`, `status`, `posted_at`, `approved_by`, `is_staff`, price overrides without `sales.discount`). Use explicit `fields`, never `__all__` for writes.
- Object-level checks on update/delete, not only list.

**Money and stock manipulation**
- Prices, totals, discounts and tax computed server side; client-sent totals ignored or only compared.
- Refund allocations cannot exceed the refundable amount; check under a row lock.
- Negative quantities, zero prices and huge values rejected by validation and DB constraints.
- Idempotency keys on payment, refund, posting and checkout; unique constraint on provider + webhook event ID.
- Race conditions: concurrent requests cannot oversell or double-refund (`select_for_update`, constraints).
- Locked accounting periods and posted journals cannot be changed through any path, including the Django admin.

**Webhooks and payments**
- Signature verified with a constant-time compare over the raw body before parsing; reject on missing/invalid signature; check timestamp to limit replay.
- Amount and currency re-checked against the stored order, never trusted from the payload.
- No card data stored or logged; use the provider's tokens.

**Authentication and sessions**
- Django password hashers; no custom crypto. Rate limit login, password reset and OTP endpoints (DRF throttling).
- Production cookies: `Secure`, `HttpOnly`, `SameSite`; CSRF enforced for session-authenticated unsafe methods; `CSRF_TRUSTED_ORIGINS` and CORS origins are explicit lists, never `*` with credentials.
- Prod settings (`config/settings/prod.py`): `DEBUG=False`, `SECURE_SSL_REDIRECT`, HSTS, `ALLOWED_HOSTS` explicit. Swagger/OpenAPI stays dev-only (ADR-0003).

**Injection and output**
- ORM only; any `raw()`, `extra()` or `cursor.execute()` uses parameters, never f-strings.
- No `mark_safe`/`|safe` on user data; no `dangerouslySetInnerHTML` in React without sanitising.
- No `eval`, `pickle` on untrusted data, `subprocess` with `shell=True`, or YAML `load` without `SafeLoader`.
- Server-side fetches to user-supplied URLs are blocked or allow-listed (SSRF).
- CSV/Excel exports escape cells starting with `=`, `+`, `-`, `@` (formula injection).

**File uploads**
- Validate size, extension and content type by inspecting the file; store outside the web root with random names; serve via signed/authorized URLs; never execute or render as HTML.

**Data exposure and logging**
- Responses do not include internal fields, password hashes, tokens, cost prices or other branches' data the caller cannot see.
- Errors go through `apps.core.exceptions`; no stack traces or SQL in responses.
- Logs and audit records include actor, action, entity, organization, branch and `request_id`, but never passwords, tokens, payment credentials or unnecessary personal data.
- Sensitive actions (role changes, price changes, stock adjustments, refunds, journal posts, period locks) write an audit record.

**Secrets, dependencies and containers**
- No secrets in code, tests, fixtures, `docker-compose.yml` or `.env.example` (placeholders only). Prod reads secrets from the environment.
- New packages pinned in `uv.lock` / `package-lock.json`, maintained, and needed. Run `uv run pip-audit` or `npm audit --omit=dev` if available and report the result.
- Dockerfiles run as a non-root user, use pinned base images, and do not copy `.env` or `.git` (check `.dockerignore`). Postgres and Redis are not published on public ports in production.
- `NEXT_PUBLIC_*` variables contain nothing secret.

## 3. Verify

For each suspected issue, trace the input from entry to effect and confirm it is exploitable as written. Where practical, write a failing test that demonstrates it (e.g. a denied-access test that currently returns 200). Do not report theoretical issues the framework already prevents.

## 4. Report

For each finding: severity (**Critical** / **High** / **Medium** / **Low**), `file:line`, the attack (who, what request, what they gain), and the fix. Critical and High block the merge. List what you checked and found clean, so the reviewer knows the coverage. Never claim the change is secure beyond what you actually checked.
