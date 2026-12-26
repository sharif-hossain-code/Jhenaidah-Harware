"""Import customers, suppliers or opening stock at go-live (DATA_MIGRATION_PLAN.md).

    python manage.py import_data customers customers.xlsx --organization jhenaidah --user owner
    python manage.py import_data opening-stock stock.csv ... --commit

Without ``--commit`` the file is only checked and nothing is saved. Products are
imported first, from the ERP's Products screen (or its import endpoint).
"""

import json
from pathlib import Path
from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser

from apps.accounts.models import User
from apps.catalog.importexport import ImportFileError, read_rows
from apps.core.importing import IMPORTERS
from apps.organizations.models import Organization


class Command(BaseCommand):
    help = "Check or import customers, suppliers or opening stock from CSV or XLSX."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("kind", choices=sorted(IMPORTERS))
        parser.add_argument("file", type=Path)
        parser.add_argument("--organization", required=True, help="Organization slug")
        parser.add_argument("--user", required=True, help="Username recorded in the audit log")
        parser.add_argument("--commit", action="store_true", help="Save (default: check only)")

    def handle(self, *args: Any, **options: Any) -> None:
        org = Organization.objects.filter(slug=options["organization"]).first()
        if org is None:
            raise CommandError("No such organization.")
        user = User.objects.filter(username=options["user"], organization=org).first()
        if user is None:
            raise CommandError("No such user in this organization.")
        path: Path = options["file"]
        importer, columns, required = IMPORTERS[options["kind"]]
        try:
            with path.open("rb") as upload:
                rows = read_rows(upload, path.name, columns, required)
        except (OSError, ImportFileError) as exc:
            raise CommandError(str(exc)) from exc
        report = importer(rows, org=org, user=user, commit=options["commit"], source=path.name)
        self.stdout.write(json.dumps(report.as_dict(), indent=2))
        if report.errors:
            raise CommandError(f"{len(report.errors)} row(s) need fixing; nothing was saved.")
        if not options["commit"]:
            self.stdout.write("Checked only. Run again with --commit to save.")
