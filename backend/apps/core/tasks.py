import logging

from celery import shared_task

logger = logging.getLogger(__name__)


@shared_task(name="core.ping")
def ping() -> str:
    """Smoke-test task used to verify that a Celery worker is consuming the queue."""
    logger.info("core.ping executed")
    return "pong"
