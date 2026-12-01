import re

import pytest
from django.core import mail
from rest_framework.test import APIClient

from apps.audit.models import AuditEvent
from conftest import PASSWORD

pytestmark = pytest.mark.django_db


def login(client: APIClient, username: str, password: str = PASSWORD):
    return client.post("/api/v1/auth/login/", {"username": username, "password": password})


def test_login_returns_profile_and_scoped_permissions(make_user, make_role, branch_a) -> None:
    user = make_user("cashier", (make_role("sales.create", name="Till"), branch_a))
    client = APIClient()
    response = login(client, "cashier")
    assert response.status_code == 200
    body = response.json()
    assert body["username"] == "cashier"
    assert body["organization"]["currency"] == "QAR"
    assert body["permissions"]["organization"] == []
    assert body["permissions"]["branches"] == [
        {"id": str(branch_a.id), "code": "A", "name": "Branch A", "permissions": ["sales.create"]}
    ]
    assert client.get("/api/v1/auth/me/").json()["id"] == str(user.id)
    assert AuditEvent.objects.filter(action="auth.login", actor=user).exists()


def test_wrong_password_is_rejected_and_audited(make_user) -> None:
    make_user("cashier")
    response = login(APIClient(), "cashier", "wrong-password")
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_credentials"
    event = AuditEvent.objects.get(action="auth.login_failed")
    assert event.actor is None
    assert event.actor_label == "cashier"
    assert "wrong-password" not in str(event.metadata)


def test_inactive_user_cannot_log_in(make_user) -> None:
    make_user("former", is_active=False)
    assert login(APIClient(), "former").status_code == 400


def test_login_requires_csrf_token() -> None:
    client = APIClient(enforce_csrf_checks=True)
    response = client.post("/api/v1/auth/login/", {"username": "a", "password": "b"})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "csrf_failed"


def test_login_from_untrusted_origin_is_rejected(make_user) -> None:
    make_user("cashier")
    client = APIClient(enforce_csrf_checks=True)
    client.get("/api/v1/auth/csrf/")
    response = client.post(
        "/api/v1/auth/login/",
        {"username": "cashier", "password": PASSWORD},
        HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value,
        HTTP_ORIGIN="https://evil.example",
    )
    assert response.status_code == 403


def test_login_with_csrf_token_from_csrf_endpoint(make_user) -> None:
    make_user("cashier")
    client = APIClient(enforce_csrf_checks=True)
    assert client.get("/api/v1/auth/csrf/").status_code == 204
    token = client.cookies["csrftoken"].value
    response = client.post(
        "/api/v1/auth/login/",
        {"username": "cashier", "password": PASSWORD},
        HTTP_X_CSRFTOKEN=token,
    )
    assert response.status_code == 200
    assert response.cookies["sessionid"]["httponly"]


def test_login_is_rate_limited(make_user) -> None:
    make_user("cashier")
    client = APIClient()
    statuses = [login(client, "cashier", "nope").status_code for _ in range(11)]
    assert statuses[:10] == [400] * 10
    assert statuses[10] == 429


def test_logout_ends_session(client_for, owner) -> None:
    client = client_for(owner)
    assert client.post("/api/v1/auth/logout/").status_code == 204
    assert client.get("/api/v1/auth/me/").status_code == 403
    assert AuditEvent.objects.filter(action="auth.logout").exists()


def test_me_requires_authentication() -> None:
    response = APIClient().get("/api/v1/auth/me/")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "not_authenticated"


def test_password_change(client_for, owner) -> None:
    client = client_for(owner)
    bad = client.post(
        "/api/v1/auth/password/change/",
        {"current_password": "wrong", "new_password": "An0ther-strong-one"},
    )
    assert bad.status_code == 400
    weak = client.post(
        "/api/v1/auth/password/change/", {"current_password": PASSWORD, "new_password": "123"}
    )
    assert weak.status_code == 400
    ok = client.post(
        "/api/v1/auth/password/change/",
        {"current_password": PASSWORD, "new_password": "An0ther-strong-one"},
    )
    assert ok.status_code == 204
    assert client.get("/api/v1/auth/me/").status_code == 200  # session kept
    owner.refresh_from_db()
    assert owner.check_password("An0ther-strong-one")
    assert AuditEvent.objects.filter(action="auth.password_changed").exists()


def test_password_reset_flow(owner) -> None:
    client = APIClient()
    response = client.post("/api/v1/auth/password/reset/", {"email": "OWNER@example.com"})
    assert response.status_code == 202
    assert len(mail.outbox) == 1
    link = re.search(r"uid=([^&\s]+)&token=([^\s]+)", str(mail.outbox[0].body))
    assert link is not None
    uid, token = link.groups()
    payload = {"uid": uid, "token": token, "new_password": "Brand-new-pass-42"}
    assert client.post("/api/v1/auth/password/reset/confirm/", payload).status_code == 204
    assert login(client, "owner", "Brand-new-pass-42").status_code == 200
    # The token is single-use: the password hash changed, so it no longer validates.
    reuse = client.post("/api/v1/auth/password/reset/confirm/", payload)
    assert reuse.status_code == 400
    assert AuditEvent.objects.filter(action="auth.password_reset_completed").exists()


def test_password_reset_does_not_reveal_unknown_emails(owner) -> None:
    response = APIClient().post("/api/v1/auth/password/reset/", {"email": "nobody@example.com"})
    assert response.status_code == 202
    assert mail.outbox == []


def test_password_reset_rejects_bad_token(owner) -> None:
    response = APIClient().post(
        "/api/v1/auth/password/reset/confirm/",
        {"uid": "garbage", "token": "nope", "new_password": "Brand-new-pass-42"},
    )
    assert response.status_code == 400
