#!/usr/bin/env python3
"""Load test for the key workflows (docs/operations/PERFORMANCE.md).

Runs against a running API with the development sample data (``seed_dev_data``):

    python3 scripts/perf/load_test.py --base http://localhost:8000 \
        --password "$DEV_SEED_PASSWORD" --users 10 --seconds 60

Each virtual user loops through a mix of staff, till and shop requests:
- staff (owner): product list, stock balances, sales summary report, sales dashboard;
- till (doha.cashier): price a cart, then check out one bag of cement for cash;
- shop (anonymous): product listing and a product page.
It prints the count, error count, median, 95th percentile and slowest time per
request type. Till checkouts create real sales, so never point it at production. When
the sample cement runs out the till refuses further sales (counted separately, not as
errors); run ``manage.py check_stock_ledger`` afterwards to confirm nothing oversold.
Only the Python standard library is used.
"""

from __future__ import annotations

import argparse
import http.cookiejar
import json
import statistics
import threading
import time
import urllib.error
import urllib.request
import uuid
from collections import defaultdict
from typing import Any


class Client:
    def __init__(self, base: str) -> None:
        self.base = base.rstrip("/")
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def csrf(self) -> str:
        return next((c.value for c in self.jar if c.name == "csrftoken"), "")

    def call(self, method: str, path: str, body: Any = None) -> tuple[int, Any]:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method)
        req.add_header("Content-Type", "application/json")
        req.add_header("Referer", self.base + "/")
        if method != "GET":
            req.add_header("X-CSRFToken", self.csrf())
        try:
            with self.opener.open(req, timeout=30) as r:
                raw = r.read()
                return r.status, json.loads(raw) if raw else None
        except urllib.error.HTTPError as e:
            return e.code, e.read()[:300]

    def login(self, username: str, password: str) -> None:
        self.call("GET", "/api/v1/auth/csrf/")
        status, body = self.call(
            "POST", "/api/v1/auth/login/", {"username": username, "password": password}
        )
        if status != 200:
            raise SystemExit(f"Sign-in as {username} failed: {status} {body!r}")


class Stats:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.times: dict[str, list[float]] = defaultdict(list)
        self.errors: dict[str, int] = defaultdict(int)

    def timed(self, name: str, fn: Any, ok: tuple[int, ...] = (200, 201)) -> Any:
        start = time.perf_counter()
        status, body = fn()
        elapsed = (time.perf_counter() - start) * 1000
        with self.lock:
            self.times[name].append(elapsed)
            if status not in ok:
                self.errors[name] += 1
        return status, body

    def report(self, seconds: float) -> str:
        lines = [
            f"{'request':<26}{'count':>7}{'errors':>8}{'median ms':>11}{'p95 ms':>9}{'max ms':>9}"
        ]
        total = 0
        for name in sorted(self.times):
            t = sorted(self.times[name])
            total += len(t)
            p95 = t[min(len(t) - 1, int(len(t) * 0.95))]
            lines.append(
                f"{name:<26}{len(t):>7}{self.errors[name]:>8}"
                f"{statistics.median(t):>11.0f}{p95:>9.0f}{t[-1]:>9.0f}"
            )
        lines.append(f"{total} requests in {seconds:.0f} s = {total / seconds:.1f} per second")
        return "\n".join(lines)


def setup_till(base: str, password: str) -> tuple[Client, str, str]:
    till = Client(base)
    till.login("doha.cashier", password)
    status, session = till.call("GET", "/api/v1/register-sessions/current/")
    if status == 204 or not session:
        _, registers = till.call("GET", "/api/v1/registers/")
        register = next(r for r in registers["results"] if r["code"] == "DOH-1")
        status, session = till.call(
            "POST",
            "/api/v1/register-sessions/open/",
            {"register": register["id"], "opening_float": "0.00"},
        )
        if status != 201:
            raise SystemExit(f"Could not open a till: {status} {session!r}")
    _, found = till.call("GET", "/api/v1/variants/?search=CEM-OPC-50")
    return till, session["id"], found["results"][0]["id"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--base", default="http://localhost:8000")
    parser.add_argument("--password", required=True)
    parser.add_argument("--users", type=int, default=10)
    parser.add_argument("--seconds", type=int, default=60)
    args = parser.parse_args()

    staff = Client(args.base)
    staff.login("owner", args.password)
    till, session_id, cement = setup_till(args.base, args.password)
    _, listing = Client(args.base).call("GET", "/api/v1/shop/products/")
    slug = listing["results"][0]["slug"]
    stats = Stats()
    deadline = time.monotonic() + args.seconds
    cart = [{"variant": cement, "quantity": "1"}]

    def user(n: int) -> None:
        shop = Client(args.base)
        while time.monotonic() < deadline:
            stats.timed("staff products", lambda: staff.call("GET", "/api/v1/products/"))
            stats.timed(
                "staff stock balances", lambda: staff.call("GET", "/api/v1/stock-balances/")
            )
            stats.timed(
                "report sales summary", lambda: staff.call("GET", "/api/v1/reports/sales-summary/")
            )
            stats.timed("dashboard sales", lambda: staff.call("GET", "/api/v1/dashboards/sales/"))
            _, quote = stats.timed(
                "till quote",
                lambda: till.call(
                    "POST", "/api/v1/sales/quote/", {"session": session_id, "lines": cart}
                ),
            )
            total = quote["total"] if isinstance(quote, dict) else "0.00"
            body = {
                "session": session_id,
                "idempotency_key": uuid.uuid4().hex,
                "lines": cart,
                "expected_total": total,
                "payments": [{"method": "cash", "amount": total, "tendered": total}],
            }
            start = time.perf_counter()
            status, _ = till.call("POST", "/api/v1/sales/checkout/", body)
            # Once the sample stock is sold, the till must refuse to oversell (409).
            name = {201: "till checkout", 409: "till refused, no stock"}.get(
                status, "till checkout"
            )
            with stats.lock:
                stats.times[name].append((time.perf_counter() - start) * 1000)
                if status not in (201, 409):
                    stats.errors[name] += 1
            stats.timed("shop listing", lambda: shop.call("GET", "/api/v1/shop/products/"))
            stats.timed(
                "shop product page", lambda: shop.call("GET", f"/api/v1/shop/products/{slug}/")
            )

    started = time.monotonic()
    threads = [threading.Thread(target=user, args=(i,)) for i in range(args.users)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    print(f"{args.users} concurrent users against {args.base}")
    print(stats.report(time.monotonic() - started))


if __name__ == "__main__":
    main()
