import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient


def test_unknown_api_route_returns_404() -> None:
    assert APIClient().get("/api/v1/does-not-exist/").status_code == 404


@pytest.mark.django_db
def test_schema_requires_staff_outside_development() -> None:
    client = APIClient()
    denied = client.get("/api/v1/schema/", {"format": "json"})
    assert denied.status_code == 403
    body = denied.json()
    assert body["error"]["code"] == "not_authenticated"
    assert body["error"]["request_id"] == denied["X-Request-ID"]

    staff = get_user_model().objects.create_user("staff", password="pw", is_staff=True)
    client.force_authenticate(staff)
    allowed = client.get("/api/v1/schema/", {"format": "json"})
    assert allowed.status_code == 200
    assert b"/api/v1/health/ready/" in allowed.content
