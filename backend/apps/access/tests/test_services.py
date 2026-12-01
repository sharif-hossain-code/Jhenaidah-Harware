from collections.abc import Callable

import pytest

from apps.access.services import (
    clear_cached_grants,
    has_permission,
    has_permission_anywhere,
    scoped_branches,
    scoped_warehouses,
)

pytestmark = pytest.mark.django_db


def test_no_assignments_means_no_access(make_user: Callable, branch_a) -> None:
    user = make_user("nobody")
    assert not has_permission(user, "branches.view")
    assert not has_permission(user, "branches.view", branch=branch_a)
    assert not has_permission_anywhere(user, "branches.view")


def test_staff_and_superuser_flags_grant_nothing(make_user: Callable, branch_a) -> None:
    user = make_user("root", is_staff=True, is_superuser=True)
    assert not has_permission(user, "branches.view", branch=branch_a)


def test_organization_scope_grants_everywhere_in_org(
    make_user, make_role, branch_a, branch_b, warehouse_b, other_branch
) -> None:
    user = make_user("gm", (make_role("branches.view", "warehouses.view"), None))
    assert has_permission(user, "branches.view")
    assert has_permission(user, "branches.view", branch=branch_b)
    assert has_permission(user, "warehouses.view", warehouse=warehouse_b)
    assert set(scoped_branches(user, "branches.view")) == {branch_a, branch_b}
    assert other_branch not in scoped_branches(user, "branches.view")


def test_branch_scope_covers_only_that_branch_and_its_warehouses(
    make_user, make_role, branch_a, branch_b, warehouse_a, warehouse_b, central_warehouse
) -> None:
    role = make_role("branches.view", "warehouses.view")
    user = make_user("mgr", (role, branch_a))
    assert has_permission(user, "branches.view", branch=branch_a)
    assert not has_permission(user, "branches.view", branch=branch_b)
    assert not has_permission(user, "branches.view")  # no org-wide grant
    assert has_permission(user, "warehouses.view", warehouse=warehouse_a)
    assert not has_permission(user, "warehouses.view", warehouse=warehouse_b)
    assert not has_permission(user, "warehouses.view", warehouse=central_warehouse)
    assert list(scoped_branches(user, "branches.view")) == [branch_a]
    assert list(scoped_warehouses(user, "warehouses.view")) == [warehouse_a]


def test_warehouse_scope_does_not_extend_to_branch(
    make_user, make_role, branch_a, warehouse_a
) -> None:
    user = make_user("store", (make_role("warehouses.view", "branches.view"), warehouse_a))
    assert has_permission(user, "warehouses.view", warehouse=warehouse_a)
    assert not has_permission(user, "branches.view", branch=branch_a)


def test_assignment_on_archived_branch_is_ignored(make_user, make_role, branch_a) -> None:
    user = make_user("mgr", (make_role("branches.view"), branch_a))
    branch_a.is_active = False
    branch_a.save()
    clear_cached_grants(user)
    assert not has_permission(user, "branches.view", branch=branch_a)


def test_inactive_user_has_no_permissions(make_user, make_role) -> None:
    user = make_user("gone", (make_role("branches.view"), None), is_active=False)
    assert not has_permission(user, "branches.view")


def test_other_organization_targets_are_denied(make_user, make_role, other_branch) -> None:
    user = make_user("gm", (make_role("branches.view"), None))
    assert not has_permission(user, "branches.view", branch=other_branch)


def test_role_from_another_organization_grants_nothing(make_user, make_role, other_org) -> None:
    foreign_role = make_role("branches.view", organization=other_org)
    user = make_user("mixed", (foreign_role, None))
    assert not has_permission(user, "branches.view")
