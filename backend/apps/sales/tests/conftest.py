"""Fixtures for till tests: a register per branch, cashiers and a branch manager."""

from collections.abc import Callable
from typing import Any

import pytest

from apps.pos.models import Register


@pytest.fixture
def register_a(org, branch_a, warehouse_a):
    return Register.objects.create(
        organization=org, branch=branch_a, warehouse=warehouse_a, code="T1", name="Till 1"
    )


@pytest.fixture
def register_a2(org, branch_a, warehouse_a):
    return Register.objects.create(
        organization=org, branch=branch_a, warehouse=warehouse_a, code="T2", name="Till 2"
    )


@pytest.fixture
def register_b(org, branch_b, warehouse_b):
    return Register.objects.create(
        organization=org, branch=branch_b, warehouse=warehouse_b, code="TB", name="Till B"
    )


@pytest.fixture
def cashier(make_user, role, branch_a):
    return make_user("cashier", (role("Cashier"), branch_a))


@pytest.fixture
def cashier2(make_user, role, branch_a):
    return make_user("cashier2", (role("Cashier"), branch_a))


@pytest.fixture
def cashier_b(make_user, role, branch_b):
    return make_user("cashier.b", (role("Cashier"), branch_b))


@pytest.fixture
def manager(make_user, role, branch_a):
    return make_user("manager", (role("Branch Manager"), branch_a))


@pytest.fixture
def manager_b(make_user, role, branch_b):
    return make_user("manager.b", (role("Branch Manager"), branch_b))


@pytest.fixture
def till(client_for) -> Callable[..., Any]:
    """``till(user, register, float="100")`` opens a session and returns (client, session)."""

    def _open(user: Any, register: Any, opening_float: str = "100.00") -> tuple[Any, dict]:
        client = client_for(user)
        r = client.post(
            "/api/v1/register-sessions/open/",
            {"register": str(register.pk), "opening_float": opening_float},
            format="json",
        )
        assert r.status_code == 201, r.content
        return client, r.json()

    return _open
