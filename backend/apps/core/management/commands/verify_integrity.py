"""Check that a database is whole and consistent: after restoring a backup, before and
after a release, or on a schedule (docs/operations/BACKUP_AND_RECOVERY.md).

    python manage.py verify_integrity            # human-readable
    python manage.py verify_integrity --json     # for scripts

Checks, per organization:
- every migration is applied;
- stock balances and average costs match the movement ledger;
- every posted journal balances, and the ledger as a whole balances;
- the inventory accounts reconcile to the stock ledger.
It also prints the number of key records, so a restored copy can be compared with the
backup's manifest. It never changes data. Exits with status 1 when a check fails.
"""

import json
from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.db.models import F, Sum

from apps.organizations.models import Organization

COUNTED = [
    ("organizations", "organizations.Organization"),
    ("users", "accounts.User"),
    ("products", "catalog.ProductVariant"),
    ("stock_movements", "inventory.StockMovement"),
    ("till_sales", "sales.Sale"),
    ("online_orders", "shop.OnlineOrder"),
    ("customers", "customers.Customer"),
    ("invoices", "orders.SalesInvoice"),
    ("supplier_invoices", "purchasing.SupplierInvoice"),
    ("journal_entries", "accounting.JournalEntry"),
    ("audit_events", "audit.AuditEvent"),
]


def record_counts() -> dict[str, int]:
    from django.apps import apps

    return {name: apps.get_model(label).objects.count() for name, label in COUNTED}


def run_checks() -> tuple[list[dict[str, Any]], dict[str, int]]:
    from apps.accounting.models import JournalLine, JournalStatus
    from apps.accounting.reports import inventory_reconciliation
    from apps.inventory.services import reconcile

    results: list[dict[str, Any]] = []
    executor = MigrationExecutor(connection)
    unapplied = executor.migration_plan(executor.loader.graph.leaf_nodes())
    results.append(
        {
            "check": "migrations",
            "ok": not unapplied,
            "detail": f"{len(unapplied)} not applied" if unapplied else "all applied",
        }
    )
    for org in Organization.objects.order_by("slug"):
        problems = reconcile(org.id)
        results.append(
            {
                "check": f"{org.slug}: stock ledger",
                "ok": not problems,
                "detail": f"{len(problems)} difference(s)" if problems else "agrees",
            }
        )
        lines = JournalLine.objects.filter(
            entry__organization=org, entry__status=JournalStatus.POSTED
        )
        unbalanced = (
            lines.values("entry_id")
            .annotate(d=Sum("debit"), c=Sum("credit"))
            .exclude(d=F("c"))
            .count()
        )
        totals = lines.aggregate(d=Sum("debit"), c=Sum("credit"))
        balanced = not unbalanced and (totals["d"] or 0) == (totals["c"] or 0)
        results.append(
            {
                "check": f"{org.slug}: journals balance",
                "ok": balanced,
                "detail": f"{unbalanced} unbalanced" if unbalanced else "all balance",
            }
        )
        inv = inventory_reconciliation(org.id)
        results.append(
            {
                "check": f"{org.slug}: inventory reconciliation",
                "ok": bool(inv["reconciled"]),
                "detail": f"difference {inv['difference']}, "
                f"{inv['unposted_events']} postings waiting",
            }
        )
    return results, record_counts()


class Command(BaseCommand):
    help = "Check migrations, the stock ledger and the books; print record counts."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--json", action="store_true", help="Print JSON")

    def handle(self, *args: Any, **options: Any) -> None:
        results, counts = run_checks()
        ok = all(r["ok"] for r in results)
        if options["json"]:
            self.stdout.write(json.dumps({"ok": ok, "checks": results, "counts": counts}))
        else:
            for r in results:
                mark = self.style.SUCCESS("ok  ") if r["ok"] else self.style.ERROR("FAIL")
                self.stdout.write(f"{mark} {r['check']}: {r['detail']}")
            for name, n in counts.items():
                self.stdout.write(f"     {name}: {n}")
        if not ok:
            raise CommandError("Integrity check failed.")
