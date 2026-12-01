"""Section 12.2 scenario 4: concurrent checkouts cannot oversell, and a checkout
sent twice at the same moment creates one sale. Real transactions, several
database connections."""

from decimal import Decimal as D

import pytest

from apps.inventory.models import StockBalance, StockMovement
from apps.inventory.services import InsufficientStock, reconcile
from apps.inventory.tests.test_concurrency import run_together
from apps.pos.services import open_session
from apps.sales import services
from apps.sales.models import Sale

pytestmark = pytest.mark.django_db(transaction=True)


def _sessions(make_user, role, branch_a, warehouse_a, org, count):
    from apps.pos.models import Register

    out = []
    for i in range(count):
        user = make_user(f"till{i}", (role("Cashier"), branch_a))
        register = Register.objects.create(
            organization=org, branch=branch_a, warehouse=warehouse_a, code=f"T{i}", name=f"Till {i}"
        )
        out.append((user, open_session(register=register, user=user, opening_float=D(0))))
    return out


def test_concurrent_checkouts_never_oversell(
    org, make_user, role, branch_a, warehouse_a, materials, stock_in
):
    cement = materials["cement"]
    stock_in(cement, warehouse_a, "5")
    tills = _sessions(make_user, role, branch_a, warehouse_a, org, 4)

    def sell(i):
        user, session = tills[i]
        return services.checkout(
            session=session,
            user=user,
            idempotency_key=f"key-{i}-abcdef",
            lines=[services.LineInput(cement, D("2"))],
            payments=[services.PaymentInput("cash", D("37.00"))],
        )

    results = run_together(4, sell)
    sold = [r for r in results if isinstance(r, tuple)]
    refused = [r for r in results if isinstance(r, InsufficientStock)]
    assert len(sold) == 2 and len(refused) == 2, results
    assert StockBalance.objects.get(variant=cement).on_hand == 1
    assert Sale.objects.filter(status="completed").count() == 2
    assert reconcile(org.id) == []


def test_the_same_checkout_sent_twice_at_once_makes_one_sale(
    org, make_user, role, branch_a, warehouse_a, materials, stock_in
):
    cement = materials["cement"]
    stock_in(cement, warehouse_a, "10")
    ((user, session),) = _sessions(make_user, role, branch_a, warehouse_a, org, 1)

    def sell(_):
        return services.checkout(
            session=session,
            user=user,
            idempotency_key="same-key-123456",
            lines=[services.LineInput(cement, D("3"))],
            payments=[services.PaymentInput("cash", D("55.50"))],
        )

    results = run_together(3, sell)
    assert all(isinstance(r, tuple) for r in results), results
    assert len({r[0].pk for r in results}) == 1
    assert sum(1 for r in results if r[1]) == 1  # exactly one created it
    assert StockMovement.objects.filter(document_type="sale").count() == 1
    assert StockBalance.objects.get(variant=cement).on_hand == 7
