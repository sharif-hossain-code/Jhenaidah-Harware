from typing import Any

from django.core.management.base import BaseCommand

from apps.accounting.outbox import process_pending


class Command(BaseCommand):
    help = "Post waiting accounting events now (the worker also does this every minute)."

    def handle(self, *args: Any, **options: Any) -> None:
        self.stdout.write(str(process_pending(limit=100000)))
