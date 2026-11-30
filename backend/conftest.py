"""Project-wide fixtures: two organizations, two branches, scoped users."""

from collections.abc import Callable
from typing import Any

import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.access.management.commands.seed_access import ensure_default_roles, sync_permissions
from apps.access.models import Permission, Role, RoleAssignment, ScopeType
from apps.accounts.models import User
from apps.organizations.models import Branch, Organization, Warehouse

PASSWORD = "Str0ng-test-pass!"


@pytest.fixture(autouse=True)
def _clear_cache() -> None:
    cache.clear()  # throttling state


@pytest.fixture
def org(db: Any) -> Organization:
    sync_permissions()
    organization = Organization.objects.create(name="Jhenaidah", slug="jhenaidah")
    ensure_default_roles(organization)
    return organization


@pytest.fixture
def other_org(org: Organization) -> Organization:
    organization = Organization.objects.create(name="Other Co", slug="other")
    ensure_default_roles(organization)
    return organization


@pytest.fixture
def branch_a(org: Organization) -> Branch:
    return Branch.objects.create(organization=org, code="A", name="Branch A")


@pytest.fixture
def branch_b(org: Organization) -> Branch:
    return Branch.objects.create(organization=org, code="B", name="Branch B")


@pytest.fixture
def warehouse_a(org: Organization, branch_a: Branch) -> Warehouse:
    return Warehouse.objects.create(organization=org, branch=branch_a, code="WA", name="WH A")


@pytest.fixture
def warehouse_b(org: Organization, branch_b: Branch) -> Warehouse:
    return Warehouse.objects.create(organization=org, branch=branch_b, code="WB", name="WH B")


@pytest.fixture
def central_warehouse(org: Organization) -> Warehouse:
    return Warehouse.objects.create(organization=org, code="WC", name="Central")


@pytest.fixture
def other_branch(other_org: Organization) -> Branch:
    return Branch.objects.create(organization=other_org, code="X", name="Other branch")


@pytest.fixture
def make_role(org: Organization) -> Callable[..., Role]:
    def _make(*codes: str, name: str | None = None, organization: Any = None) -> Role:
        role = Role.objects.create(
            organization=organization or org, name=name or "role-" + "-".join(codes)
        )
        role.permissions.set(Permission.objects.filter(code__in=codes))
        return role

    return _make


@pytest.fixture
def make_user(org: Organization) -> Callable[..., User]:
    def _make(
        username: str,
        *assignments: tuple[Role, Any],
        organization: Any = None,
        **fields: Any,
    ) -> User:
        user = User.objects.create_user(
            username, password=PASSWORD, organization=organization or org, **fields
        )
        for role, target in assignments:
            scope: dict[str, Any]
            if target is None:
                scope = {"scope_type": ScopeType.ORGANIZATION}
            elif isinstance(target, Branch):
                scope = {"scope_type": ScopeType.BRANCH, "branch": target}
            else:
                scope = {"scope_type": ScopeType.WAREHOUSE, "warehouse": target}
            RoleAssignment.objects.create(user=user, role=role, **scope)
        return user

    return _make


@pytest.fixture
def owner(org: Organization, make_user: Callable[..., User]) -> User:
    role = Role.objects.get(organization=org, name="Business Owner")
    return make_user("owner", (role, None), email="owner@example.com")


@pytest.fixture
def client_for() -> Callable[[User | None], APIClient]:
    """A session-authenticated API client for ``user`` (anonymous for ``None``)."""

    def _client(user: User | None) -> APIClient:
        client = APIClient()
        if user is not None:
            client.force_login(user)
        return client

    return _client
