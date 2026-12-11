"""Run the operational checks; exit 1 when any is critical. With ``--alert`` the failing
checks are emailed to ``OPS_ALERT_EMAILS`` (docs/operations/MONITORING_AND_INCIDENTS.md)."""

import json
from typing import Any

from django.conf import settings
from django.core.mail import send_mail
from django.core.management.base import BaseCommand, CommandError, CommandParser

from apps.core.monitoring import overall, run_checks


class Command(BaseCommand):
    help = "Check the database, Redis, worker heartbeat, postings, emails and backups."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--json", action="store_true", help="Print JSON")
        parser.add_argument("--alert", action="store_true", help="Email failing checks")

    def handle(self, *args: Any, **options: Any) -> None:
        checks = run_checks()
        state = overall(checks)
        if options["json"]:
            self.stdout.write(
                json.dumps({"status": state, "checks": [c.as_dict() for c in checks]})
            )
        else:
            for c in checks:
                self.stdout.write(f"{c.status:<8} {c.name:<20} {c.detail}")
            self.stdout.write(f"overall: {state}")
        failing = [c for c in checks if c.status != "ok"]
        if options["alert"] and failing and settings.OPS_ALERT_EMAILS:
            body = "\n".join(f"{c.status.upper()}: {c.name}: {c.detail}" for c in failing)
            send_mail(
                f"[Jhenaidah ERP] {state}: {', '.join(c.name for c in failing)}",
                body + "\n\nSee docs/operations/MONITORING_AND_INCIDENTS.md.",
                settings.DEFAULT_FROM_EMAIL,
                settings.OPS_ALERT_EMAILS,
            )
        if state == "critical":
            raise CommandError("A critical check failed.")
