"""Permission resolution. The backend's single answer to "may this user do X here?".

Rules (ADR-0004):

- Access is denied unless an active role assignment grants the permission.
- An ``organization`` assignment grants the permission everywhere in the
  user's organization. A ``branch`` assignment grants it for that branch and
  the warehouses belonging to it. A ``warehouse`` assignment grants it for that
  warehouse only.
- A check without a branch or warehouse (for organization-level actions such
  as managing roles) is satisfied only by an organization-wide grant.
- ``is_staff`` and ``is_superuser`` grant nothing through the API.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from django.db.models import Q, QuerySet

from apps.organizations.models import Branch, Warehouse

from .models import RoleAssignment, ScopeType

if TYPE_CHECKING:
    from apps.accounts.models import User

_CACHE_ATTR = "_access_grants"


@dataclass(frozen=True)
class Grants:
    organization_wide: frozenset[str] = frozenset()
    by_branch: dict[uuid.UUID, frozenset[str]] = field(default_factory=dict)
    by_warehouse: dict[uuid.UUID, frozenset[str]] = field(default_factory=dict)

    def all_codes(self) -> set[str]:
        codes = set(self.organization_wide)
        for group in (*self.by_branch.values(), *self.by_warehouse.values()):
            codes |= group
        return codes


EMPTY = Grants()


def get_grants(user: Any) -> Grants:
    """Collect the user's grants once per request (cached on the user object)."""
    if not getattr(user, "is_authenticated", False) or not user.is_active:
        return EMPTY
    if user.organization_id is None:
        return EMPTY
    cached = getattr(user, _CACHE_ATTR, None)
    if cached is not None:
        return cached

    org_wide: set[str] = set()
    by_branch: dict[uuid.UUID, set[str]] = defaultdict(set)
    by_warehouse: dict[uuid.UUID, set[str]] = defaultdict(set)
    assignments = (
        RoleAssignment.objects.filter(user=user, role__organization_id=user.organization_id)
        .exclude(scope_type=ScopeType.BRANCH, branch__is_active=False)
        .exclude(scope_type=ScopeType.WAREHOUSE, warehouse__is_active=False)
        .prefetch_related("role__permissions")
    )
    for assignment in assignments:
        codes = {p.code for p in assignment.role.permissions.all()}
        if assignment.scope_type == ScopeType.ORGANIZATION:
            org_wide |= codes
        elif assignment.scope_type == ScopeType.BRANCH and assignment.branch_id:
            by_branch[assignment.branch_id] |= codes
        elif assignment.scope_type == ScopeType.WAREHOUSE and assignment.warehouse_id:
            by_warehouse[assignment.warehouse_id] |= codes

    grants = Grants(
        organization_wide=frozenset(org_wide),
        by_branch={k: frozenset(v) for k, v in by_branch.items()},
        by_warehouse={k: frozenset(v) for k, v in by_warehouse.items()},
    )
    setattr(user, _CACHE_ATTR, grants)
    return grants


def clear_cached_grants(user: Any) -> None:
    if hasattr(user, _CACHE_ATTR):
        delattr(user, _CACHE_ATTR)


def has_permission(
    user: Any,
    code: str,
    *,
    branch: Branch | None = None,
    warehouse: Warehouse | None = None,
) -> bool:
    """True if ``user`` holds ``code`` for the given target (or organization-wide)."""
    grants = get_grants(user)
    # A target in another organization is never accessible, whatever the grant.
    for target in (branch, warehouse):
        if target is not None and target.organization_id != user.organization_id:
            return False
    if code in grants.organization_wide:
        return True
    if warehouse is not None:
        if code in grants.by_warehouse.get(warehouse.id, frozenset()):
            return True
        if warehouse.branch_id is None:
            return False
        return code in grants.by_branch.get(warehouse.branch_id, frozenset())
    if branch is not None:
        return code in grants.by_branch.get(branch.id, frozenset())
    return False


def has_permission_anywhere(user: Any, code: str) -> bool:
    """True if ``code`` is granted in at least one scope. Used to allow list endpoints,
    whose querysets are then narrowed with the ``scoped_*`` selectors."""
    return code in get_grants(user).all_codes()


def scoped_branches(user: Any, code: str) -> QuerySet[Branch]:
    grants = get_grants(user)
    qs = Branch.objects.filter(organization_id=user.organization_id)
    if code in grants.organization_wide:
        return qs
    ids = [b for b, codes in grants.by_branch.items() if code in codes]
    return qs.filter(id__in=ids)


def scoped_warehouses(user: Any, code: str) -> QuerySet[Warehouse]:
    grants = get_grants(user)
    qs = Warehouse.objects.filter(organization_id=user.organization_id)
    if code in grants.organization_wide:
        return qs
    branch_ids = [b for b, codes in grants.by_branch.items() if code in codes]
    warehouse_ids = [w for w, codes in grants.by_warehouse.items() if code in codes]
    return qs.filter(Q(branch_id__in=branch_ids) | Q(id__in=warehouse_ids))


def organization_wide_codes(user: User) -> frozenset[str]:
    return get_grants(user).organization_wide
