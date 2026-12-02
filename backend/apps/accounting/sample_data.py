"""Development data: the starting chart, this year's periods and the history posted."""

from typing import Any

from django.db import transaction

from .backfill import backfill
from .chart import install_default_chart
from .models import FiscalYear
from .posting import business_today
from .services import create_fiscal_year


def seed_sample_accounting(org: Any, user: Any) -> None:
    install_default_chart(org.pk, user=user)
    start = business_today().replace(month=1, day=1)
    if not FiscalYear.objects.filter(organization=org, start_date=start).exists():
        create_fiscal_year(org.pk, start_date=start, user=user)
    backfill(org.pk)

    def post() -> None:
        from .outbox import process_pending

        process_pending(limit=100000, organization_id=org.pk)

    transaction.on_commit(post)
