# Performance

## Guards that run on every change

`backend/tests/test_query_counts.py` measures the queries for the busiest lists and
reports with a few rows, then with five times as many. The count must not grow, so a
query per row (an "N+1") fails the test. Covered:

- products, variants, stock balances, stock movements and till sales;
- the stock valuation, sales summary, product profitability and low-stock reports;
- the sales and stock dashboards;
- the public shop product listing.

The guard found four lists that ran queries per row, now fixed:

- the shop product listing: an organization and price-list lookup per item, now one shared price context;
- stock valuation: a product lookup per row;
- low stock: a balance query per reorder rule;
- the stock dashboard, which uses both reports.

## Load test

`scripts/perf/load_test.py` (standard library only) runs concurrent virtual users
through a mix of staff, till and shop requests against a running API with the sample
data. See the script's header for how to run it. Never point it at production: till
checkouts create real sales.

### Result, 2 December 2026

Run in the development container: 4 CPUs, PostgreSQL and Redis in Docker on the same
machine, the API under gunicorn with 3 workers and `DEBUG` off, a Celery worker and
scheduler running, a fresh sample database, and 10 concurrent users for 60 seconds.

| Request | Count | Errors | Median ms | 95th percentile ms | Slowest ms |
|---|---:|---:|---:|---:|---:|
| Sales dashboard | 578 | 0 | 139 | 176 | 636 |
| Sales summary report | 578 | 0 | 118 | 158 | 333 |
| Shop listing | 578 | 0 | 119 | 193 | 527 |
| Shop product page | 578 | 0 | 123 | 172 | 274 |
| Staff product list | 578 | 0 | 116 | 159 | 623 |
| Stock balances | 578 | 0 | 125 | 178 | 331 |
| Till quote | 578 | 0 | 119 | 154 | 326 |
| Till checkout (sold) | 60 | 0 | 296 | 611 | 643 |
| Till checkout refused, no stock | 518 | 0 | 136 | 166 | 196 |

That is 4,624 requests in 61 seconds (76 per second) with no errors.

The sample till had 60 bags of cement. Exactly 60 sales went through, and every later
attempt was refused with "insufficient stock" while ten users raced for the last bags.
Afterwards:

- `verify_integrity` passed: the stock ledger agrees, the 121 journals all balance, and the inventory reconciliation shows no difference with nothing waiting to post;
- `ops_check` showed the worker heartbeat current and no postings waiting.

**What it means.** Five branches with a few tills each, plus the shop, will make far
fewer than 76 requests a second, so the suggested server has ample headroom. Till
checkouts are the slowest requests because they lock stock rows and write the sale,
payments, movements and posting event in one transaction. Under contention for the same
item they still finished within 0.65 seconds.

**Not yet measured:** the production server itself, over the internet from Qatar, with
real data volumes. Repeat the test on the staging server with an imported copy of the
real catalogue before go-live, and record it here.
