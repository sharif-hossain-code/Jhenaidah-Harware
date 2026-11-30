import logging

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.core.logging import RequestIDFilter


def test_response_has_generated_request_id() -> None:
    response = APIClient().get(reverse("health-live"))
    request_id = response["X-Request-ID"]
    assert len(request_id) == 32


def test_valid_incoming_request_id_is_propagated() -> None:
    response = APIClient().get(reverse("health-live"), HTTP_X_REQUEST_ID="abc-123-def-456")
    assert response["X-Request-ID"] == "abc-123-def-456"


@pytest.mark.parametrize("bad", ["short", "has spaces in it", "x" * 200, "inject\nnewline-123"])
def test_malformed_incoming_request_id_is_replaced(bad: str) -> None:
    response = APIClient().get(reverse("health-live"), HTTP_X_REQUEST_ID=bad)
    assert response["X-Request-ID"] != bad
    assert len(response["X-Request-ID"]) == 32


def test_log_filter_sets_placeholder_outside_requests() -> None:
    record = logging.LogRecord("t", logging.INFO, __file__, 1, "msg", None, None)
    assert RequestIDFilter().filter(record) is True
    assert record.request_id == "-"  # type: ignore[attr-defined]
