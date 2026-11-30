from unittest import mock

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.core.health import CheckResult


@pytest.fixture
def client() -> APIClient:
    return APIClient()


def test_liveness_is_public_and_ok(client: APIClient) -> None:
    response = client.get(reverse("health-live"))
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "jhenaidah-api"}


@pytest.mark.django_db
def test_readiness_checks_real_database_and_redis(client: APIClient) -> None:
    response = client.get(reverse("health-ready"))
    body = response.json()
    assert response.status_code == 200, body
    assert body["status"] == "ok"
    assert body["checks"]["database"]["status"] == "ok"
    assert body["checks"]["redis"]["status"] == "ok"
    assert body["time_zone"] == "Asia/Qatar"
    assert body["currency"] == "QAR"


@pytest.mark.django_db
def test_readiness_returns_503_when_a_dependency_fails(client: APIClient) -> None:
    failing = CheckResult(ok=False, latency_ms=1.0, error="redis unavailable")
    with mock.patch("apps.core.views.check_redis", return_value=failing):
        response = client.get(reverse("health-ready"))
    body = response.json()
    assert response.status_code == 503
    assert body["status"] == "degraded"
    assert body["checks"]["redis"] == {
        "status": "error",
        "latency_ms": 1.0,
        "error": "redis unavailable",
    }
    # Internal exception details must never leak to the client.
    assert "Traceback" not in response.content.decode()
