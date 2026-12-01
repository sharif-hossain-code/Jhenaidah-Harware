"""Queue ``core.ping`` on the real broker and wait for a worker to answer.

Usage: ``python manage.py celery_smoke_test [--timeout 15]``
"""

from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser

from apps.core.tasks import ping


class Command(BaseCommand):
    help = "Verify that a Celery worker executes a task end to end."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--timeout", type=float, default=15.0)

    def handle(self, *args: Any, **options: Any) -> None:
        result = ping.apply_async()
        try:
            value = result.get(timeout=options["timeout"])
        except Exception as exc:
            raise CommandError(f"Celery smoke test failed: {exc!r}") from exc
        if value != "pong":
            raise CommandError(f"Unexpected task result: {value!r}")
        self.stdout.write(self.style.SUCCESS(f"Celery worker answered: {value}"))
