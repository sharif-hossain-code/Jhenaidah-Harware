"""DRF integration for ``apps.access.services``."""

from __future__ import annotations

from typing import Any

from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.views import APIView

from .services import has_permission, has_permission_anywhere


class ActionPermission(BasePermission):
    """Require the permission the view maps to the current action.

    Views declare ``action_permissions = {"list": "branches.view", ...}``. An
    action without an entry is denied. Actions in ``organization_wide_actions``
    need an organization-wide grant; other actions need the permission in at
    least one scope, and the view narrows its queryset and checks the target
    scope of writes.
    """

    message = "You do not have permission to perform this action."

    def has_permission(self, request: Request, view: APIView) -> bool:
        user = request.user
        if not user or not user.is_authenticated or getattr(user, "organization_id", None) is None:
            return False
        code = required_permission(view)
        if code is None:
            return False
        if getattr(view, "action", None) in getattr(view, "organization_wide_actions", set()):
            return has_permission(user, code)
        return has_permission_anywhere(user, code)


def required_permission(view: APIView) -> str | None:
    mapping: dict[str, str] = getattr(view, "action_permissions", {})
    action = getattr(view, "action", None) or (view.request.method or "").lower()
    return mapping.get(action)


def require_scope(user: Any, code: str, **target: Any) -> None:
    """Raise 403 unless ``user`` holds ``code`` for the target branch/warehouse."""
    if not has_permission(user, code, **target):
        raise PermissionDenied("You do not have permission for this branch or warehouse.")


def current_org_id(request: Request) -> Any:
    """Organization of the authenticated caller. ``ActionPermission`` guarantees one."""
    org_id = getattr(request.user, "organization_id", None)
    if org_id is None:
        raise PermissionDenied("Your account is not linked to an organization.")
    return org_id
