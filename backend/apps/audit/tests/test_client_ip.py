"""The audit log records the visitor's address, not the proxy's, and cannot be fooled."""

import pytest
from django.test import RequestFactory, override_settings

from apps.audit.services import record_event

PROXY = "172.18.0.9"


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("proxies", "forwarded", "expected"),
    [
        (1, "203.0.113.7", "203.0.113.7"),
        (1, "2001:db8::7", "2001:db8::7"),
        (1, "198.51.100.1, 203.0.113.7", "203.0.113.7"),  # the visitor wrote the first one
        (2, "198.51.100.1, 203.0.113.7, 10.0.0.2", "203.0.113.7"),  # behind a load balancer
        (1, "not-an-address", PROXY),
        (1, None, PROXY),
        (0, "203.0.113.7", PROXY),  # no proxy: the header is not trusted
    ],
)
def test_audit_events_record_the_visitors_address(proxies, forwarded, expected):
    headers = {} if forwarded is None else {"X-Forwarded-For": forwarded}
    request = RequestFactory().get("/", REMOTE_ADDR=PROXY, headers=headers)
    with override_settings(TRUSTED_PROXY_COUNT=proxies):
        event = record_event("test.action", request=request)
    event.refresh_from_db()
    assert event.ip_address == expected
