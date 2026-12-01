"""Customer messages about online orders (the notification foundation).

Each message is recorded once per order and kind (``OrderNotification``), then sent
by a Celery task after the transaction commits, so a retried request or a duplicate
payment event never sends it twice. Messages go by email in the order's language.
SMS or WhatsApp can be added as another channel later.
"""

from __future__ import annotations

from typing import Any

from django.conf import settings
from django.db import transaction

from .models import NotificationKind, OnlineOrder, OrderNotification

SUBJECTS: dict[str, dict[str, str]] = {
    "en": {
        NotificationKind.PLACED: "We received your order {number}",
        NotificationKind.CONFIRMED: "Payment received for order {number}",
        NotificationKind.READY: "Order {number} is ready for pickup",
        NotificationKind.CANCELLED: "Order {number} was cancelled",
        NotificationKind.REFUNDED: "Refund issued for order {number}",
    },
    "ar": {
        NotificationKind.PLACED: "استلمنا طلبك {number}",
        NotificationKind.CONFIRMED: "تم استلام الدفع للطلب {number}",
        NotificationKind.READY: "الطلب {number} جاهز للاستلام",
        NotificationKind.CANCELLED: "تم إلغاء الطلب {number}",
        NotificationKind.REFUNDED: "تم رد المبلغ للطلب {number}",
    },
}

BODIES: dict[str, dict[str, str]] = {
    "en": {
        NotificationKind.PLACED: (
            "Thank you for your order. Total: {total} {currency}.\n"
            "Pay within {minutes} minutes to keep the items reserved."
        ),
        NotificationKind.CONFIRMED: (
            "We received {total} {currency}. We will let you know when it is ready."
        ),
        NotificationKind.READY: "Your order is ready to collect at {warehouse}.",
        NotificationKind.CANCELLED: "Your order was cancelled. Nothing was charged.",
        NotificationKind.REFUNDED: (
            "We refunded {refunded} {currency} to your original payment method."
        ),
    },
    "ar": {
        NotificationKind.PLACED: (
            "شكراً لطلبك. الإجمالي: {total} {currency}.\n"
            "يرجى الدفع خلال {minutes} دقيقة للاحتفاظ بالمنتجات."
        ),
        NotificationKind.CONFIRMED: (
            "استلمنا مبلغ {total} {currency}. سنبلغك عندما يصبح طلبك جاهزاً."
        ),
        NotificationKind.READY: "طلبك جاهز للاستلام من {warehouse}.",
        NotificationKind.CANCELLED: "تم إلغاء طلبك ولم يتم خصم أي مبلغ.",
        NotificationKind.REFUNDED: "تم رد مبلغ {refunded} {currency} إلى وسيلة الدفع الأصلية.",
    },
}


def queue(order: OnlineOrder, kind: str) -> OrderNotification | None:
    """Record the message (once) and send it after the current transaction commits."""
    notification, created = OrderNotification.objects.get_or_create(
        order=order, kind=kind, channel="email", defaults={"recipient": order.contact_email}
    )
    if not created:
        return None
    from .tasks import send_order_notification

    pk = str(notification.pk)
    transaction.on_commit(lambda: send_order_notification.delay(pk))
    return notification


def render(order: OnlineOrder, kind: str) -> tuple[str, str]:
    lang = order.language if order.language in SUBJECTS else "en"
    values: dict[str, Any] = {
        "number": order.number,
        "total": order.total,
        "currency": order.currency,
        "refunded": order.refunded_total,
        "minutes": _timeout(order),
        "warehouse": order.warehouse.name_ar
        if lang == "ar" and order.warehouse.name_ar
        else order.warehouse.name,
    }
    link = f"{settings.FRONTEND_URL}/{lang}/orders/{order.number}?key={order.access_token}"
    subject = SUBJECTS[lang][kind].format(**values)
    body = BODIES[lang][kind].format(**values) + f"\n\n{link}\n"
    return subject, body


def _timeout(order: OnlineOrder) -> int:
    return max(int((order.expires_at - order.created_at).total_seconds() // 60), 1)
