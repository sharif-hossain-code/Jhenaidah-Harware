import logging

from celery import shared_task

logger = logging.getLogger(__name__)


@shared_task(name="core.ping")
def ping() -> str:
    """Smoke-test task used to verify that a Celery worker is consuming the queue."""
    logger.info("core.ping executed")
    return "pong"


@shared_task(name="core.heartbeat")
def heartbeat() -> str:
    """Run by the scheduler every minute; monitoring alerts when it stops (ops_check)."""
    from .monitoring import record_heartbeat

    record_heartbeat()
    return "ok"
