"""The posting outbox (ADR-0011).

Business services call :func:`enqueue` inside their own transaction, so the event
exists exactly when the sale, payment or stock movement does. After commit a
Celery task (and a beat schedule, as a safety net) runs :func:`process_pending`,
which turns each event into one journal using ``apps.accounting.rules``.

Events that cannot be posted (no open period, a missing mapping) are kept as
*failed* with the reason, shown to accountants and posted again with
:func:`retry` once the cause is fixed. Nothing is lost and nothing posts twice:
``(organization, kind, source_id)`` is unique on events and on journals.
"""

from __future__ import annotations

import datetime
import logging
from typing import Any

from django.db import IntegrityError, transaction
from django.utils import timezone

from .models import EventKind, EventStatus, JournalEntry, JournalKind, PostingEvent
from .posting import AccountingError, local_date, post_journal

logger = logging.getLogger(__name__)


def enqueue(
    organization_id: Any,
    kind: str,
    source_id: Any,
    *,
    number: str = "",
    payload: dict[str, Any] | None = None,
    occurred_at: datetime.datetime | None = None,
) -> PostingEvent | None:
    """Record that ``kind``/``source_id`` needs a journal. Safe to call twice."""
    if not transaction.get_connection().in_atomic_block:
        raise RuntimeError("enqueue() must run inside the business transaction.")
    try:
        with transaction.atomic():
            event = PostingEvent.objects.create(
                organization_id=organization_id,
                kind=kind,
                source_id=str(source_id),
                source_number=number[:60],
                occurred_at=occurred_at or timezone.now(),
                payload=payload or {},
            )
    except IntegrityError:
        return None  # already recorded
    transaction.on_commit(_schedule, robust=True)
    return event


def _schedule() -> None:
    from .tasks import post_pending_events

    post_pending_events.delay()


def process_pending(*, limit: int = 500, organization_id: Any = None) -> dict[str, int]:
    """Post waiting events, oldest first. Returns counts by outcome."""
    qs = PostingEvent.objects.filter(status=EventStatus.PENDING)
    if organization_id is not None:
        qs = qs.filter(organization_id=organization_id)
    counts = {"posted": 0, "failed": 0, "skipped": 0}
    for event_id in list(qs.order_by("id").values_list("id", flat=True)[:limit]):
        outcome = process(event_id)
        if outcome in counts:
            counts[outcome] += 1
    return counts


def process(event_id: int, *, user: Any = None, allow_closed: bool = False) -> str:
    """Post one event. Never raises for accounting problems: they are stored on the
    event. Returns the event's new status (or ``busy`` if another worker has it)."""
    from . import rules

    with transaction.atomic():
        event = (
            PostingEvent.objects.select_for_update(skip_locked=True)
            .filter(pk=event_id, status=EventStatus.PENDING)
            .first()
        )
        if event is None:
            return "busy"
        event.attempts += 1
        event.processed_at = timezone.now()
        try:
            with transaction.atomic():
                plan = rules.build(event)
                if plan is None:
                    event.status = EventStatus.SKIPPED
                    event.error_code, event.error = "", ""
                else:
                    date = event.post_on or plan.date
                    entry = post_journal(
                        organization_id=event.organization_id,
                        date=date,
                        lines=plan.lines,
                        memo=plan.memo,
                        kind=JournalKind.AUTOMATIC,
                        user=user,
                        source=(event.kind, event.source_id, event.source_number),
                        allow_closed=allow_closed,
                        reversal_of=plan.reversal_of,
                    )
                    event.journal = entry
                    event.status = EventStatus.POSTED
                    event.error_code, event.error = "", ""
        except AccountingError as exc:
            event.status = EventStatus.FAILED
            event.error_code = str(exc.get_codes())[:40]
            event.error = str(exc.detail)[:300]
        except Exception as exc:  # a bug, or data the rules did not expect
            logger.exception("posting event %s failed", event.pk)
            event.status = EventStatus.FAILED
            event.error_code = "internal_error"
            event.error = f"{type(exc).__name__}: {exc}"[:300]
        event.save()
        return event.status


def retry(
    event: PostingEvent, *, user: Any, post_on: datetime.date | None = None,
    allow_closed: bool = False,
) -> PostingEvent:  # fmt: skip
    """Try a failed event again, optionally on another date (a late posting)."""
    with transaction.atomic():
        locked = PostingEvent.objects.select_for_update().get(pk=event.pk)
        if locked.status != EventStatus.FAILED:
            raise AccountingError("Only events that need attention can be retried.", "not_failed")
        locked.status = EventStatus.PENDING
        if post_on is not None:
            locked.post_on = post_on
        locked.save(update_fields=["status", "post_on"])
    process(event.pk, user=user, allow_closed=allow_closed)
    event.refresh_from_db()
    return event


def event_date(event: PostingEvent) -> datetime.date:
    return local_date(event.occurred_at)


def journal_for(organization_id: Any, kind: str, source_id: str) -> JournalEntry | None:
    return JournalEntry.objects.filter(
        organization_id=organization_id, source_type=kind, source_id=source_id
    ).first()


__all__ = ["EventKind", "enqueue", "process", "process_pending", "retry"]
