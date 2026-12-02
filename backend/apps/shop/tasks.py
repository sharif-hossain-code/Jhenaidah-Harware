import logging

from celery import shared_task
from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone

from .models import NotificationStatus, OrderNotification

logger = logging.getLogger(__name__)


@shared_task(name="shop.send_order_notification")
def send_order_notification(notification_id: str) -> str:
    from .notifications import render

    notification = (
        OrderNotification.objects.select_related("order__warehouse")
        .filter(pk=notification_id)
        .first()
    )
    if notification is None or notification.status == NotificationStatus.SENT:
        return "skipped"
    subject, body = render(notification.order, notification.kind, notification.details)
    try:
        send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [notification.recipient])
    except Exception as exc:  # noqa: BLE001 - recorded, and visible to staff
        notification.status = NotificationStatus.FAILED
        notification.error = str(exc)[:300]
        notification.save(update_fields=["status", "error", "updated_at"])
        logger.warning("order notification %s failed", notification_id)
        return "failed"
    notification.status = NotificationStatus.SENT
    notification.sent_at = timezone.now()
    notification.save(update_fields=["status", "sent_at", "updated_at"])
    return "sent"


@shared_task(name="shop.expire_unpaid_orders")
def expire_unpaid_orders() -> int:
    from .services import expire_unpaid_orders as expire

    return expire()
