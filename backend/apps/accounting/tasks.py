from celery import shared_task

from .outbox import process_pending


@shared_task(name="accounting.post_pending_events")
def post_pending_events() -> dict[str, int]:
    """Post waiting accounting events. Runs after each business commit and every minute."""
    return process_pending()
