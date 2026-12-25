"""Phase 10: a customer email that fails is retried with backoff and marked failed only
after the last attempt."""

from unittest import mock

import pytest
from celery.exceptions import Retry

from apps.shop.models import NotificationStatus, OrderNotification
from apps.shop.tasks import EMAIL_RETRIES, send_order_notification

from .helpers import add, checkout

pytestmark = pytest.mark.django_db


def test_a_failed_email_is_retried_then_marked_failed(
    store, shopper, materials, stock_in, warehouse_b, django_capture_on_commit_callbacks
):
    stock_in(materials["cement"], warehouse_b, "5", "14.00")
    add(shopper, (materials["cement"], "1"))
    with django_capture_on_commit_callbacks(execute=False):
        assert checkout(shopper, "43.50").status_code == 201
    note = OrderNotification.objects.get()
    with mock.patch("apps.shop.tasks.send_mail", side_effect=OSError("smtp down")):
        send_order_notification.push_request(retries=0, is_eager=False)
        try:
            with (
                mock.patch.object(send_order_notification, "retry", side_effect=Retry()) as retry,
                pytest.raises(Retry),
            ):
                send_order_notification.run(str(note.pk))
        finally:
            send_order_notification.pop_request()
        assert retry.call_args.kwargs["countdown"] == 60
        note.refresh_from_db()
        assert note.status == NotificationStatus.QUEUED  # still waiting for a retry

        send_order_notification.push_request(retries=EMAIL_RETRIES, is_eager=False)
        try:
            assert send_order_notification.run(str(note.pk)) == "failed"
        finally:
            send_order_notification.pop_request()
    note.refresh_from_db()
    assert note.status == NotificationStatus.FAILED and note.error == "smtp down"
    # A later successful attempt sends it.
    assert send_order_notification.run(str(note.pk)) == "sent"
