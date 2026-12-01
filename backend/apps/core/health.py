"""Dependency checks used by the readiness endpoint."""

import logging
import time
from dataclasses import dataclass

import redis
from django.conf import settings
from django.db import connection

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CheckResult:
    ok: bool
    latency_ms: float
    error: str | None = None

    def as_dict(self) -> dict[str, object]:
        result: dict[str, object] = {
            "status": "ok" if self.ok else "error",
            "latency_ms": round(self.latency_ms, 1),
        }
        if self.error:
            result["error"] = self.error
        return result


def check_database() -> CheckResult:
    start = time.perf_counter()
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except Exception as exc:  # noqa: BLE001 - any failure means "not ready"
        logger.warning("Database health check failed: %s", exc.__class__.__name__)
        return CheckResult(False, _elapsed(start), "database unavailable")
    return CheckResult(True, _elapsed(start))


def check_redis() -> CheckResult:
    start = time.perf_counter()
    try:
        client = redis.Redis.from_url(
            settings.REDIS_URL, socket_connect_timeout=2, socket_timeout=2
        )
        client.ping()
    except Exception as exc:  # noqa: BLE001
        logger.warning("Redis health check failed: %s", exc.__class__.__name__)
        return CheckResult(False, _elapsed(start), "redis unavailable")
    return CheckResult(True, _elapsed(start))


def _elapsed(start: float) -> float:
    return (time.perf_counter() - start) * 1000
