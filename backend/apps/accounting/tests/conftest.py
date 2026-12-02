from typing import Any

import pytest

from apps.accounting.chart import install_default_chart
from apps.accounting.models import Account, CashBankAccount
from apps.accounting.posting import business_today
from apps.accounting.services import create_fiscal_year
from apps.sales.tests.conftest import cashier, manager, register_a, till  # noqa: F401
from apps.suppliers.models import Supplier


@pytest.fixture
def books(org):
    """The starting chart and a fiscal year around today."""
    install_default_chart(org.pk)
    today = business_today()
    create_fiscal_year(org.pk, start_date=today.replace(month=1, day=1), user=None)
    return org


@pytest.fixture
def acct(books) -> Any:
    """``acct("1200")``: an account by code."""
    return lambda code: Account.objects.get(organization=books, code=code)


@pytest.fixture
def bank(books) -> CashBankAccount:
    return CashBankAccount.objects.get(organization=books, name="Main bank account")


@pytest.fixture
def accountant(make_user, role):
    return make_user("accountant", (role("Accountant"), None))


@pytest.fixture
def supplier(org):
    return Supplier.objects.create(organization=org, code="QNC", name="Qatar National Cement")
