"""Rebuild balances and average costs from the movement ledger and report differences.

    python manage.py check_stock_ledger              # all organizations
    python manage.py check_stock_ledger --organization jhenaidah

Exits with status 1 when anything differs, so it can run on a schedule or in CI.
It never changes data: a difference is investigated and corrected with a
reversing or adjusting movement.
"""

from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser

from apps.inventory.services import reconcile
from apps.organizations.models import Organization


class Command(BaseCommand):
    help = "Check that stock balances and average costs match the movement ledger."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--organization", help="Organization slug (default: all)")

    def handle(self, *args: Any, **options: Any) -> None:
        orgs = Organization.objects.all()
        if options["organization"]:
            orgs = orgs.filter(slug=options["organization"])
        failures = 0
        for org in orgs:
            problems = reconcile(org.id)
            if not problems:
                self.stdout.write(self.style.SUCCESS(f"{org.slug}: ledger and balances agree."))
                continue
            failures += len(problems)
            for p in problems:
                self.stdout.write(self.style.ERROR(
                    f"{org.slug}: {p.kind} {p.key}: ledger {p.expected}, stored {p.actual}"
                ))  # fmt: skip
        if failures:
            raise CommandError(f"{failures} difference(s) found.")
