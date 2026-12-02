import datetime
from decimal import Decimal as D
from typing import Any

import pytest

from apps.accounting.chart import install_default_chart
from apps.accounting.posting import business_today
from apps.accounting.services import create_fiscal_year
from apps.customers.models import Customer, CustomerType
from apps.sales.tests.conftest import cashier, manager, register_a, till  # noqa: F401


@pytest.fixture
def books(org):
    """The starting chart and a fiscal year covering the last two months and today."""
    install_default_chart(org.pk)
    start = (business_today() - datetime.timedelta(days=70)).replace(day=1)
    create_fiscal_year(org.pk, start_date=start, user=None)
    return org


@pytest.fixture
def stocked(materials, stock_in, warehouse_a):
    """Cement (18.50 a bag, cost 14.00) and tiles (35.00/30.00 a m², cost 22.50) in WH A."""
    stock_in(materials["cement"], warehouse_a, "100", "14")
    stock_in(materials["tile"], warehouse_a, "200", "22.5")
    return materials


@pytest.fixture
def contractor(org) -> Customer:
    return Customer.objects.create(
        organization=org, code="C-100", name="Al Noor Contracting", email="ap@alnoor.example",
        customer_type=CustomerType.CONTRACTOR, credit_limit=D("1000"), payment_terms_days=30,
    )  # fmt: skip


@pytest.fixture
def retail(org) -> Customer:
    return Customer.objects.create(organization=org, code="C-200", name="Walk-in Ahmed")


@pytest.fixture
def salesperson(make_user, role, branch_a):
    return make_user("sales.a", (role("Salesperson"), branch_a))


@pytest.fixture
def accountant(make_user, role):
    return make_user("accountant", (role("Accountant"), None))


@pytest.fixture
def doc(branch_a, warehouse_a) -> Any:
    """``doc(customer, [line, ...], **extra)``: a quotation or order request body."""

    def _doc(customer: Customer, lines: list[dict[str, Any]], **extra: Any) -> dict[str, Any]:
        return {"customer": str(customer.pk), "branch": str(branch_a.pk),
                "warehouse": str(warehouse_a.pk), "lines": lines, **extra}  # fmt: skip

    return _doc


def item(variant: Any, quantity: str, **extra: Any) -> dict[str, Any]:
    return {"variant": str(variant.pk), "quantity": quantity, **extra}
