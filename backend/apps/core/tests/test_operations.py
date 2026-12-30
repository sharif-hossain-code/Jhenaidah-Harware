"""Phase 10: production settings refuse unsafe values, and monitoring reports the
worker, postings, emails and backups without exposing business data."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from django.core.cache import cache
from django.core.management import CommandError, call_command
from django.test import override_settings

from apps.core.monitoring import HEARTBEAT_KEY, record_heartbeat, run_checks, scrub_event

BACKEND = Path(__file__).resolve().parents[3]
STRONG_KEY = "k" * 20 + "9f3Qz7LmP2xV8nR4tY6wB1cD5eH0jK" + "s" * 10


def run_prod(code: str, **env: str) -> subprocess.CompletedProcess[str]:
    base = {k: v for k, v in os.environ.items() if not k.startswith("DJANGO_")}
    base.update(
        DJANGO_SETTINGS_MODULE="config.settings.prod",
        DATABASE_URL=os.environ.get("DATABASE_URL", "postgres://x:x@localhost/x"),
        REDIS_URL="redis://localhost:6379/0",
        **env,
    )
    return subprocess.run(  # noqa: S603 - fixed interpreter and test-owned code
        [sys.executable, "-c", code],
        cwd=BACKEND,
        env=base,
        capture_output=True,
        text=True,
        timeout=120,
    )


SETUP = "import django; django.setup(); "


def test_production_settings_refuse_weak_secrets_and_missing_hosts():
    weak = run_prod(
        SETUP,
        DJANGO_SECRET_KEY="dev-only-insecure-secret-key-change-me",
        DJANGO_ALLOWED_HOSTS="erp.example.qa",
    )
    assert weak.returncode != 0 and "DJANGO_SECRET_KEY" in weak.stderr
    no_hosts = run_prod(SETUP, DJANGO_SECRET_KEY=STRONG_KEY)
    assert no_hosts.returncode != 0 and "DJANGO_ALLOWED_HOSTS" in no_hosts.stderr
    sandbox = run_prod(
        SETUP,
        DJANGO_SECRET_KEY=STRONG_KEY,
        DJANGO_ALLOWED_HOSTS="erp.example.qa",
        PAYMENT_SANDBOX_ENABLED="true",
    )
    assert sandbox.returncode != 0 and "PAYMENT_SANDBOX_WEBHOOK_SECRET" in sandbox.stderr


def test_production_settings_pass_the_deployment_check():
    ok = run_prod(
        "import django; django.setup(); from django.core.management import call_command; "
        "call_command('check', deploy=True, fail_level='WARNING'); "
        "from django.conf import settings as s; "
        "print(s.DEBUG, s.SESSION_COOKIE_SECURE, s.CSRF_COOKIE_SECURE, s.SECURE_HSTS_SECONDS, "
        "s.PAYMENT_SANDBOX_ENABLED, s.EMAIL_BACKEND, s.TRUSTED_PROXY_COUNT, "
        "s.REST_FRAMEWORK['NUM_PROXIES'])",
        DJANGO_SECRET_KEY=STRONG_KEY,
        DJANGO_ALLOWED_HOSTS="erp.example.qa",
    )
    assert ok.returncode == 0, ok.stderr
    assert ok.stdout.splitlines()[-1].split() == [
        "False",
        "True",
        "True",
        "31536000",
        "False",
        "django.core.mail.backends.smtp.EmailBackend",
        "1",
        "1",
    ]


@pytest.mark.django_db
def test_ops_endpoint_needs_its_token(client):
    assert client.get("/api/v1/health/ops/").status_code == 404
    with override_settings(OPS_CHECK_TOKEN="t" * 40):
        assert client.get("/api/v1/health/ops/").status_code == 404
        wrong = client.get("/api/v1/health/ops/", HTTP_AUTHORIZATION="Bearer nope")
        assert wrong.status_code == 404
        cache.delete(HEARTBEAT_KEY)
        down = client.get("/api/v1/health/ops/", HTTP_AUTHORIZATION="Bearer " + "t" * 40)
        assert down.status_code == 503
        worker = next(c for c in down.json()["checks"] if c["name"] == "worker")
        assert worker["status"] == "critical"
        record_heartbeat()
        up = client.get("/api/v1/health/ops/", HTTP_AUTHORIZATION="Bearer " + "t" * 40)
        assert up.status_code == 200
        names = {c["name"]: c["status"] for c in up.json()["checks"]}
        assert names == {
            "database": "ok",
            "redis": "ok",
            "worker": "ok",
            "accounting_postings": "ok",
            "customer_emails": "ok",
            "backups": "warning",
        }


@pytest.mark.django_db
def test_backup_age_and_ops_check_command(tmp_path, monkeypatch, capsys, mailoutbox):
    record_heartbeat()
    monkeypatch.setenv("BACKUP_DIR", str(tmp_path))
    assert {c.name: c.status for c in run_checks()}["backups"] == "critical"
    with override_settings(OPS_ALERT_EMAILS=["ops@example.qa"]), pytest.raises(CommandError):
        call_command("ops_check", "--alert")
    assert "backups" in mailoutbox[-1].subject and "no backup found" in mailoutbox[-1].body
    (tmp_path / "2026-12-02T0100").mkdir()
    (tmp_path / "2026-12-02T0100" / "database.dump").write_bytes(b"PGDMP")
    call_command("ops_check")
    assert "overall: ok" in capsys.readouterr().out


def test_error_reports_carry_no_credentials_or_request_bodies():
    event = {
        "request": {
            "data": {"password": "x"},
            "cookies": {"sessionid": "abc"},
            "query_string": "token=1",
            "headers": {"Authorization": "Bearer x", "X-CSRFToken": "y", "Accept": "json"},
        },
        "user": {"email": "a@b.c"},
        "extra": {"card_number": "4111", "order": "WEB-000001"},
    }
    out = scrub_event(event, {})
    assert "data" not in out["request"] and "cookies" not in out["request"]
    assert "query_string" not in out["request"] and "user" not in out
    assert out["request"]["headers"] == {
        "Authorization": "[removed]",
        "X-CSRFToken": "[removed]",
        "Accept": "json",
    }
    assert out["extra"] == {"card_number": "[removed]", "order": "WEB-000001"}
