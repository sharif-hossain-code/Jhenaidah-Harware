"""Prepare an organization for accounting: starting chart of accounts and mappings
(only what is missing), a fiscal year, events for records made before accounting
existed, and a first posting run."""

import datetime
from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser

from apps.accounting.backfill import backfill
from apps.accounting.chart import install_default_chart
from apps.accounting.models import FiscalYear
from apps.accounting.outbox import process_pending
from apps.accounting.posting import business_today
from apps.accounting.services import create_fiscal_year
from apps.organizations.models import Organization


class Command(BaseCommand):
    help = "Install the starting chart of accounts, a fiscal year, and post history."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("organization", help="Organization slug")
        parser.add_argument(
            "--year-start",
            help="First day of the fiscal year to create (YYYY-MM-01). Default: 1 January "
            "of the current year.",
        )
        parser.add_argument("--skip-history", action="store_true")

    def handle(self, *args: Any, **options: Any) -> None:
        org = Organization.objects.filter(slug=options["organization"]).first()
        if org is None:
            raise CommandError("No organization with that slug.")
        created = install_default_chart(org.pk)
        self.stdout.write(f"Chart: {created}")
        today = business_today()
        start = (
            datetime.date.fromisoformat(options["year_start"])
            if options["year_start"]
            else today.replace(month=1, day=1)
        )
        if not FiscalYear.objects.filter(
            organization=org, start_date__lte=start, end_date__gte=start
        ).exists():
            year = create_fiscal_year(org.pk, start_date=start, user=None)
            self.stdout.write(f"Fiscal year {year.name} created.")
        if not options["skip_history"]:
            self.stdout.write(f"Queued history: {backfill(org.pk)}")
        self.stdout.write(f"Posted: {process_pending(limit=100000, organization_id=org.pk)}")
