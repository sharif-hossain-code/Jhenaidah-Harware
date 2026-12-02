"""Phase 10 go-live import: files are checked whole before anything is saved, re-running
updates instead of duplicating, opening stock is valued and posted once, and every
saved import is audited."""

from decimal import Decimal as D

import pytest
from django.core.management import CommandError, call_command

from apps.audit.models import AuditEvent
from apps.customers.models import CreditChange, Customer
from apps.inventory.models import StockBalance, StockMovement
from apps.inventory.services import reconcile
from apps.suppliers.models import Supplier

pytestmark = pytest.mark.django_db


def write(tmp_path, name, text):
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return str(path)


def test_customers_are_checked_then_imported_and_updated(org, owner, tmp_path):
    good = write(
        tmp_path,
        "customers.csv",
        "code,name,customer_type,phone,credit_limit,payment_terms_days\n"
        "al-noor,Al Noor Contracting,contractor,5550001,50000,30\n"
        "WALKIN2,Walk-in two,,,,\n",
    )
    call_command("import_data", "customers", good, organization="jhenaidah", user="owner")
    assert not Customer.objects.exists()  # checked only

    call_command(
        "import_data", "customers", good, organization="jhenaidah", user="owner", commit=True
    )
    noor = Customer.objects.get(code="AL-NOOR")
    assert (noor.customer_type, noor.credit_limit, noor.payment_terms_days) == (
        "contractor",
        D("50000.00"),
        30,
    )
    assert CreditChange.objects.filter(customer=noor).count() == 1  # credit history kept
    assert AuditEvent.objects.filter(action="customer.imported").count() == 1

    # Running it again with a change updates instead of duplicating.
    changed = write(tmp_path, "again.csv", "code,name,credit_limit\nAL-NOOR,Al Noor LLC,60000\n")
    call_command(
        "import_data", "customers", changed, organization="jhenaidah", user="owner", commit=True
    )
    noor.refresh_from_db()
    assert Customer.objects.count() == 2 and noor.name == "Al Noor LLC"
    assert noor.credit_limit == D("60000.00")


def test_one_bad_row_saves_nothing(org, owner, tmp_path):
    bad = write(
        tmp_path,
        "suppliers.csv",
        "code,name,currency,payment_terms_days\n"
        "QNC,Qatar National Cement,QAR,30\n"
        "BAD CODE,Spaces are not allowed,QAR,30\n"
        "GTC,,QAR,30\n"
        "QNC,Duplicate,QAR,30\n",
    )
    with pytest.raises(CommandError, match="3 row"):
        call_command(
            "import_data", "suppliers", bad, organization="jhenaidah", user="owner", commit=True
        )
    assert not Supplier.objects.exists()
    assert not AuditEvent.objects.filter(action="supplier.imported").exists()


def test_opening_stock_is_valued_once_and_reconciles(org, owner, warehouse_a, materials, tmp_path):
    stock = write(
        tmp_path,
        "stock.csv",
        "warehouse,sku,quantity,unit_cost\n"
        f"{warehouse_a.code},CEM-OPC-50,120,14.25\n"
        f"{warehouse_a.code.lower()},tile-6060-bg,288,22.50\n",
    )
    call_command(
        "import_data", "opening-stock", stock, organization="jhenaidah", user="owner", commit=True
    )
    cement = StockBalance.objects.get(variant=materials["cement"], warehouse=warehouse_a)
    assert cement.on_hand == D("120")
    moves = StockMovement.objects.filter(movement_type="opening")
    assert moves.count() == 2
    assert sum(m.value for m in moves) == D("120") * D("14.25") + D("288") * D("22.50")
    assert reconcile(org.id) == []
    # A second run is refused: opening stock is entered once per item and warehouse.
    with pytest.raises(CommandError):
        call_command(
            "import_data",
            "opening-stock",
            stock,
            organization="jhenaidah",
            user="owner",
            commit=True,
        )
    assert StockMovement.objects.filter(movement_type="opening").count() == 2
    unknown = write(tmp_path, "unknown.csv", "warehouse,sku,quantity,unit_cost\nNOPE,X,1,1\n")
    with pytest.raises(CommandError):
        call_command(
            "import_data",
            "opening-stock",
            unknown,
            organization="jhenaidah",
            user="owner",
            commit=True,
        )


def test_create_organization_sets_up_a_new_database(db, monkeypatch, client):
    from apps.access.models import RoleAssignment
    from apps.accounts.models import User
    from apps.catalog.models import UnitOfMeasure
    from apps.organizations.models import Organization

    monkeypatch.setenv("OWNER_PASSWORD", "short")
    with pytest.raises(CommandError):
        call_command(
            "create_organization",
            slug="acme",
            name="Acme",
            owner_username="boss",
            owner_email="boss@example.qa",
        )
    assert not Organization.objects.filter(slug="acme").exists()

    monkeypatch.setenv("OWNER_PASSWORD", "A-much-Str0nger-passphrase")
    call_command(
        "create_organization",
        slug="acme",
        name="Acme Hardware",
        owner_username="boss",
        owner_email="boss@example.qa",
    )
    org = Organization.objects.get(slug="acme")
    boss = User.objects.get(username="boss")
    assert boss.organization == org and boss.check_password("A-much-Str0nger-passphrase")
    grant = RoleAssignment.objects.get(user=boss)
    assert (grant.role.name, grant.scope_type) == ("Business Owner", "organization")
    assert UnitOfMeasure.objects.filter(organization=org, code="m2").exists()
    assert AuditEvent.objects.filter(action="organization.created").count() == 1
    with pytest.raises(CommandError, match="already exists"):
        call_command(
            "create_organization",
            slug="acme",
            name="Again",
            owner_username="boss2",
            owner_email="b@example.qa",
        )
    # The owner can sign in and sees their organization.
    assert (
        client.post(
            "/api/v1/auth/login/",
            {"username": "boss", "password": "A-much-Str0nger-passphrase"},
            content_type="application/json",
        ).status_code
        == 200
    )
