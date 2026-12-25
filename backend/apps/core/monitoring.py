"""Operational checks for monitoring and alerting (docs/operations/MONITORING_AND_INCIDENTS.md).

Each check returns a status of ``ok``, ``warning`` or ``critical`` with a short detail.
The checks report counts and ages only, never customer, staff or payment data."""

from __future__ import annotations

import datetime
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from django.core.cache import cache
from django.utils import timezone

from .health import check_database, check_redis

HEARTBEAT_KEY = "ops:worker-heartbeat"
SENSITIVE_KEYS = ("password", "token", "secret", "authorization", "cookie", "csrf", "card", "iban")


@dataclass(frozen=True)
class OpsCheck:
    name: str
    status: str  # ok | warning | critical
    detail: str

    def as_dict(self) -> dict[str, str]:
        return {"name": self.name, "status": self.status, "detail": self.detail}


def record_heartbeat() -> None:
    cache.set(HEARTBEAT_KEY, timezone.now().isoformat(), timeout=24 * 60 * 60)


def _age(minutes: float) -> str:
    return f"{minutes:.0f} min" if minutes < 120 else f"{minutes / 60:.1f} h"


def check_worker(max_minutes: int = 5) -> OpsCheck:
    value = cache.get(HEARTBEAT_KEY)
    if not value:
        return OpsCheck("worker", "critical", "no heartbeat from the task worker and scheduler")
    age = (timezone.now() - datetime.datetime.fromisoformat(value)).total_seconds() / 60
    if age > max_minutes:
        return OpsCheck("worker", "critical", f"last heartbeat {_age(age)} ago")
    return OpsCheck("worker", "ok", f"last heartbeat {_age(age)} ago")


def check_postings(max_minutes: int = 15) -> OpsCheck:
    from apps.accounting.models import EventStatus, PostingEvent

    failed = PostingEvent.objects.filter(status=EventStatus.FAILED).count()
    cutoff = timezone.now() - datetime.timedelta(minutes=max_minutes)
    stuck = PostingEvent.objects.filter(status=EventStatus.PENDING, created_at__lt=cutoff).count()
    if stuck:
        return OpsCheck(
            "accounting_postings",
            "critical",
            f"{stuck} waiting longer than {max_minutes} min; {failed} need attention",
        )
    if failed:
        return OpsCheck("accounting_postings", "warning", f"{failed} need attention")
    return OpsCheck("accounting_postings", "ok", "nothing waiting")


def check_notifications(hours: int = 24) -> OpsCheck:
    from apps.shop.models import NotificationStatus, OrderNotification

    since = timezone.now() - datetime.timedelta(hours=hours)
    failed = OrderNotification.objects.filter(
        status=NotificationStatus.FAILED, updated_at__gte=since
    ).count()
    if failed:
        return OpsCheck("customer_emails", "warning", f"{failed} failed in the last {hours} h")
    return OpsCheck("customer_emails", "ok", f"none failed in the last {hours} h")


def check_backups(max_hours: int = 26) -> OpsCheck:
    folder = os.environ.get("BACKUP_DIR", "")
    if not folder:
        return OpsCheck("backups", "warning", "BACKUP_DIR is not set, so backups are not checked")
    dumps = sorted(Path(folder).glob("*/database.dump"), key=lambda p: p.stat().st_mtime)
    if not dumps:
        return OpsCheck("backups", "critical", "no backup found")
    age = (timezone.now().timestamp() - dumps[-1].stat().st_mtime) / 3600
    if age > max_hours:
        return OpsCheck("backups", "critical", f"newest backup is {age:.1f} h old")
    return OpsCheck("backups", "ok", f"newest backup is {age:.1f} h old")


def run_checks() -> list[OpsCheck]:
    out = []
    for name, result in (("database", check_database()), ("redis", check_redis())):
        out.append(
            OpsCheck(
                name,
                "ok" if result.ok else "critical",
                f"{result.latency_ms:.0f} ms" if result.ok else (result.error or ""),
            )
        )
    if out[0].status != "ok":
        return out
    for check in (check_worker, check_postings, check_notifications, check_backups):
        try:
            out.append(check())
        except Exception as exc:  # noqa: BLE001 - a broken check is itself an alert
            out.append(
                OpsCheck(check.__name__.removeprefix("check_"), "critical", exc.__class__.__name__)
            )
    return out


def overall(checks: list[OpsCheck]) -> str:
    states = {c.status for c in checks}
    return "critical" if "critical" in states else "warning" if "warning" in states else "ok"


def _scrub(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            k: "[removed]" if any(s in str(k).lower() for s in SENSITIVE_KEYS) else _scrub(v)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_scrub(v) for v in value]
    return value


def scrub_event(event: Any, hint: dict[str, Any]) -> Any:
    """Sentry ``before_send``: drop request bodies, cookies and user details, and blank
    any value whose key looks like a credential."""
    request = event.get("request") or {}
    for key in ("data", "cookies", "query_string"):
        request.pop(key, None)
    if "headers" in request:
        request["headers"] = _scrub(request["headers"])
    event.pop("user", None)
    if "extra" in event:
        event["extra"] = _scrub(event["extra"])
    return event
