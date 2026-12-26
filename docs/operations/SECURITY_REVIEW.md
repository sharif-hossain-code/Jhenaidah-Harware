# Security review and threat model

Phase 10 review of the whole system before go-live. It covers what is protected, who
might attack it, the controls in place and their tests, and the risks that remain. Re-run
the automated parts on every change; repeat the whole review before each major release.

- **Date:** 2 December 2026
- **Scope:** ERP, till, online shop, API, background jobs, the production stack (`docker-compose.prod.yml`) and its operation.
- **Out of scope until built:** a real payment provider, hardware peripherals (on hold) and statutory payroll.

## Assets

| Asset | Why it matters |
|---|---|
| Money records: sales, payments, refunds, journals, credit | Theft, fraud and false accounts |
| Stock and its cost | Shrinkage, overselling, false valuation |
| Customer data: names, phones, addresses, balances, credit | Privacy (Qatar PDPPL), competitive value |
| Staff data: ID numbers, bank accounts, pay | Privacy; pay is confidential even from HR |
| Staff and shop credentials and sessions | Gateway to everything above |
| Private prices, costs and margins | Commercially sensitive; never public (section 7.9) |
| The audit log | Evidence; must not be altered |
| Backups and `.env.production` | Hold all of the above |

## Who might attack

- **An outsider on the internet:** credential stuffing, scraping prices and stock, injection, abuse of the public shop and webhook endpoints, denial of service.
- **A customer:** another customer's orders, changed prices or totals, replayed payments, refunds beyond what was paid.
- **A staff member beyond their role:** a cashier giving discounts or refunds, a branch seeing another branch, HR seeing pay, someone editing posted records or the audit log.
- **A compromised staff account or device:** a till left signed in, a phished password.
- **Insider with server access:** reading secrets or backups.

## Threats and controls (STRIDE)

| Threat | Control | Evidence |
|---|---|---|
| **Spoofing:** stolen or guessed passwords | Django password validators; login rate limit (10/min) and password-reset limits; generic failure messages; sessions expire after 12 idle hours; secure, HTTP-only, SameSite cookies in production | `tests/test_auth.py`, `apps/core/tests/test_operations.py` |
| Spoofing: fake payment confirmations | The webhook signature is checked; events are stored once per event id; amounts must match the payment | `apps/shop/tests/test_orders.py`, `tests/test_business_scenario.py` |
| Spoofing: shop customers calling staff endpoints | Shop accounts are a separate model, not staff users; staff endpoints need a staff session | `apps/shop` tests, permission review test |
| **Tampering:** changing prices or totals in requests | Prices are resolved on the server; the client's expected total must match; overrides need permission and are audited | `apps/sales/tests/test_checkout.py`, `apps/pricing` tests |
| Tampering: editing posted stock movements or journals | Append-only ledgers, enforced by database triggers; corrections are reversals | Phase 3 and 7 tests |
| Tampering: repeated requests double-charging or double-issuing | Idempotency keys on till and online checkout; unique posting-event keys | `tests/test_business_scenario.py` (replays) |
| Tampering: overselling under concurrency | Row locks and database checks forbid negative stock | `apps/sales/tests/test_concurrent_checkout.py`; load test (60 bags sold, 518 refused, ledger agrees) |
| **Repudiation:** denying an action | Audit events for sensitive actions, with actor, time, IP address and request id; the audit log is append-only; no secrets in metadata | `tests/test_audit_and_data_integrity.py` |
| **Information disclosure:** another branch's or organization's data | Every query is scoped to the caller's organization and branch or warehouse grants | `tests/test_branch_isolation.py` |
| Information disclosure: costs and pay | `products.view_cost` gates cost fields; `payroll.view` gates pay; personal details need `employees.manage` | catalogue, HR and reporting tests |
| Information disclosure: exact stock and private prices in the shop | The shop shows in stock, low or out only, and retail prices only | shop tests |
| Information disclosure: API schema and internals | The schema is staff-only outside development; errors return a request id, not a trace; `DEBUG` is off in production | `apps/core/tests/test_api_conventions.py` |
| Information disclosure: error reports leaking data | Sentry is optional; request bodies, cookies, query strings and user details are stripped, and credential-like keys blanked | `test_error_reports_carry_no_credentials_or_request_bodies` |
| Information disclosure: CSV formula injection in exports | Cells starting with `= + - @` are escaped | inventory export tests |
| **Denial of service** | Login, password and checkout rate limits; 20 MB request limit at the proxy; gunicorn timeouts; reports limited to two years | settings, `deploy/Caddyfile` |
| **Elevation of privilege:** reaching an action without permission | Deny by default: every endpoint needs sign-in plus a permission key mapped per action; actions without a key are refused | **`apps/access/tests/test_permission_review.py`** (below) |
| Elevation: a role granting too much | Default roles reviewed in the generated matrix; only Super Admin and Business Owner can manage roles | `PERMISSIONS_MATRIX.md`, `test_default_roles_use_only_catalogue_keys` |
| Clickjacking and cross-site scripting | `X-Frame-Options: DENY` and `frame-ancestors 'none'`; content security policy; React escapes output; no raw HTML from users | `frontend/src/lib/security-headers.test.ts` |
| Cross-site request forgery | Django CSRF on every session-authenticated write; SameSite cookies; trusted origins only | `apps/core/tests` |

## Permission review

`apps/access/tests/test_permission_review.py` runs with the backend tests on every change:

1. **Every API endpoint** (over 150 routes) is one of three kinds:
   - on the reviewed public list below;
   - on the self-service list (sign out, own profile, own password);
   - an endpoint that requires sign-in, checks a permission per action, and uses only keys that exist in the catalogue.
   A new endpoint that forgets its permission fails the test.
2. The default roles use only catalogue keys, and only Super Admin and the Business Owner can manage roles.
3. Anonymous users and signed-in users without roles are refused on every staff list endpoint (over 60 checked).
4. `PERMISSIONS_MATRIX.md` matches the code.

**Public endpoints (reviewed):**

- Health checks: the liveness and readiness checks reveal no data; the ops check needs its token and answers 404 without it.
- Staff sign-in, the CSRF cookie and password reset, all rate-limited.
- The shop catalogue, cart, checkout, customer account and order pages. Each customer sees only their own orders or carts; anonymous order tracking needs the order number plus the email or phone.
- Quick order, buy again and product recommendations (reviewed 26 December 2026). Quick order is rate-limited and takes 100 lines at most; buy again needs a shop sign-in and reads only that account's orders; recommendations take 20 products at most. All show the same prices and stock labels as the catalogue, never costs or exact stock.
- The payment webhook (signature-checked).
- The sandbox payment pages, which are off in production.

The role-by-role grants were reviewed against the spec's role descriptions (section 6) in
[PERMISSIONS_MATRIX.md](PERMISSIONS_MATRIX.md). Notable decisions:

- Cashiers cannot refund or discount beyond the threshold without a manager's approval at the till.
- Branch managers see their branches only.
- Only organization-wide grants see costs across branches, the books, payroll and customer balances.
- HR sees personal details but not pay.
- The accountant cannot approve the payroll they calculated.

## Dependency scan

| Date | Backend (`pip-audit` on the locked production dependencies) | Frontend (`npm audit --omit=dev`) |
|---|---|---|
| 2 Dec 2026 | No known vulnerabilities | 0 vulnerabilities |

Re-run before each release:

```bash
cd backend && uv export --frozen --no-dev --no-hashes > /tmp/req.txt && uvx pip-audit -r /tmp/req.txt
cd frontend && npm audit --omit=dev
```

## Findings from this review

| # | Finding | Severity | Status |
|---|---|---|---|
| 1 | Receiving a purchase order without a freight amount crashed (500); found by the new business-scenario test | High (blocks receiving) | **Fixed** (`ReceiveSerializer` defaults are decimals) |
| 2 | The shop product list, stock valuation, low-stock report and stock dashboard ran queries per row, a slowdown and denial-of-service risk as the catalogue grows | Medium | **Fixed**; guarded by `tests/test_query_counts.py` |
| 3 | Production settings did not refuse a weak secret key or empty allowed hosts | Medium | **Fixed**: start-up fails |
| 4 | Customer emails that failed were not retried | Low | **Fixed**: three retries with backoff, then marked failed and alerted |
| 5 | No content security policy on web pages | Medium | **Fixed** for production builds; the full browser suite passes with it |
| 6 | The content security policy allows inline scripts (Next.js needs them without nonces) | Low | Accepted; scripts still load only from this site. Move to nonces later |
| 7 | `/admin/` is reachable from the internet (superusers only) | Low | Accepted; optional IP allowlist documented in DEPLOYMENT.md |
| 8 | No second factor for staff sign-in | Medium | **Open: recommended before go-live** for the owner, accountant and administrators |
| 9 | No real payment provider yet; online card payments are not possible in production | Not a defect | Open (owner's choice of provider) |

No critical or data-integrity defects are open.

## Remaining risks and recommendations

- Turn on two-factor sign-in for staff with organization-wide grants (finding 8).
- Use a password manager for `.env.production`, and keep backups encrypted off-site.
- Keep the server patched (unattended upgrades) and allow SSH by key only.
- Review the audit log weekly for refunds, overrides and permission changes.
- An external penetration test before the shop takes real card payments.
