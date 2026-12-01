import pytest
from django.core.management import call_command
from django.db import IntegrityError, connection, transaction

from apps.access.models import Permission, Role, RoleAssignment
from apps.audit.models import AuditEvent
from apps.audit.services import record_event
from apps.organizations.models import Branch

pytestmark = pytest.mark.django_db


def test_audit_events_cannot_be_changed_or_deleted(owner) -> None:
    event = record_event("test.action", actor=owner)
    event.action = "tampered"
    with pytest.raises(PermissionError):
        event.save()
    with pytest.raises(PermissionError):
        event.delete()
    with pytest.raises(PermissionError):
        AuditEvent.objects.all().update(action="x")
    with pytest.raises(PermissionError):
        AuditEvent.objects.all().delete()


def test_database_trigger_blocks_raw_sql_changes(owner) -> None:
    record_event("test.action", actor=owner)
    with (
        pytest.raises(Exception, match="immutable"),  # noqa: B017
        transaction.atomic(),
        connection.cursor() as cursor,
    ):
        cursor.execute("UPDATE audit_auditevent SET action = 'x'")
    with (
        pytest.raises(Exception, match="immutable"),  # noqa: B017
        transaction.atomic(),
        connection.cursor() as cursor,
    ):
        cursor.execute("DELETE FROM audit_auditevent")


def test_sensitive_metadata_is_redacted(owner) -> None:
    event = record_event(
        "test.action", actor=owner, metadata={"password": "p", "nested": {"api_token": "t"}}
    )
    assert event.metadata == {"password": "[redacted]", "nested": {"api_token": "[redacted]"}}


def test_audit_log_api_is_scoped_and_read_only(
    client_for, owner, make_user, make_role, other_org
) -> None:
    record_event("visible.action", actor=owner)
    record_event("hidden.action", organization_id=other_org.id)
    client = client_for(owner)
    actions = [e["action"] for e in client.get("/api/v1/audit-events/").json()["results"]]
    assert "visible.action" in actions
    assert "hidden.action" not in actions
    assert client.post("/api/v1/audit-events/", {"action": "forged"}).status_code in (403, 405)
    clerk = make_user("clerk", (make_role("branches.view"), None))
    assert client_for(clerk).get("/api/v1/audit-events/").status_code == 403


def test_branch_codes_are_unique_case_insensitively(org) -> None:
    Branch.objects.create(organization=org, code="DOH", name="Doha")
    with pytest.raises(IntegrityError):
        Branch.objects.create(organization=org, code="doh", name="Doha again")


def test_role_assignment_scope_constraint(owner, org, branch_a) -> None:
    role = Role.objects.get(organization=org, name="Cashier")
    with pytest.raises(IntegrityError):
        RoleAssignment.objects.create(
            user=owner, role=role, scope_type="organization", branch=branch_a
        )


def test_seed_access_is_idempotent_and_keeps_admin_edits(org) -> None:
    cashier = Role.objects.get(organization=org, name="Cashier")
    cashier.permissions.add(Permission.objects.get(code="sales.discount"))
    call_command("seed_access", verbosity=0)
    call_command("seed_access", verbosity=0)
    assert Role.objects.filter(organization=org, name="Cashier").count() == 1
    assert cashier.permissions.filter(code="sales.discount").exists()


def test_seed_dev_data_refuses_without_debug(settings) -> None:
    from django.core.management.base import CommandError

    settings.DEBUG = False
    with pytest.raises(CommandError):
        call_command("seed_dev_data", password="whatever-123")


def test_seed_dev_data_is_repeatable_and_prices_resolve(settings, db) -> None:
    from decimal import Decimal

    from apps.catalog.models import ProductVariant
    from apps.customers.models import Customer
    from apps.pricing.services import resolve_price

    settings.DEBUG = True
    call_command("seed_dev_data", password="whatever-123", verbosity=0)
    call_command("seed_dev_data", password="whatever-123", verbosity=0)
    assert ProductVariant.objects.count() == 8
    cement = ProductVariant.objects.get(sku="CEM-OPC-50")
    al_noor = Customer.objects.get(code="C-0001")
    assert resolve_price(cement, quantity=Decimal("600"), customer=al_noor).unit_price == Decimal(
        "15.90"
    )
