"""Manager approval at the till.

A cashier who lacks a permission (a discount, a void, a refund, cash paid out)
asks a manager to type their own username and password on the POS. The backend
checks the manager's permission *in the same branch* and hands back a signed,
short-lived token that names the cashier, the permission and the branch. The
cashier's next request carries the token; it is accepted once. Both the grant and
the use are audited, so the log shows who approved what.
"""

from __future__ import annotations

import secrets
from typing import Any

from django.contrib.auth import authenticate
from django.core import signing
from django.core.cache import cache
from rest_framework.exceptions import APIException, PermissionDenied

from apps.access.services import has_permission
from apps.audit.services import record_event
from apps.organizations.models import Branch

SALT = "pos.approval"
MAX_AGE_SECONDS = 300
# Permissions a manager may approve on someone else's till.
APPROVABLE = {
    "sales.discount", "sales.cancel", "sales.refund", "pos.cash_adjustment",
    "customers.credit_override",
}  # fmt: skip


class ApprovalRequired(PermissionDenied):
    default_code = "approval_required"


class ApprovalInvalid(APIException):
    status_code = 403
    default_code = "approval_invalid"
    default_detail = "This approval is not valid. Ask the manager to approve again."


def grant(
    *,
    cashier: Any,
    username: str,
    password: str,
    permission: str,
    branch: Branch,
    request: Any = None,
) -> tuple[str, Any]:
    """Check the manager's credentials and permission; return ``(token, manager)``."""
    if permission not in APPROVABLE:
        raise PermissionDenied("This action cannot be approved at the till.")
    approver = authenticate(request, username=username, password=password)
    reason = ""
    if approver is None or approver.organization_id != cashier.organization_id:
        reason = "Wrong username or password."
    elif not has_permission(approver, permission, branch=branch):
        reason = "This person is not allowed to approve that here."
    if reason:
        record_event(
            "pos.approval_refused",
            actor=cashier,
            organization_id=cashier.organization_id,
            branch_id=branch.pk,
            request=request,
            metadata={"permission": permission, "approver_username": username, "reason": reason},
        )
        raise PermissionDenied(reason)
    assert approver is not None
    nonce = secrets.token_hex(8)
    token = signing.dumps(
        {
            "a": str(approver.pk),
            "c": str(cashier.pk),
            "p": permission,
            "b": str(branch.pk),
            "n": nonce,
        },
        salt=SALT,
    )
    record_event(
        "pos.approval_granted",
        actor=approver,
        organization_id=cashier.organization_id,
        branch_id=branch.pk,
        request=request,
        metadata={"permission": permission, "cashier": cashier.username},
    )
    return token, approver


def authorizer(user: Any, permission: str, branch: Branch, token: str | None) -> Any:
    """Who authorizes ``permission`` for ``user`` here: the user, or the approving manager.

    Raises ``ApprovalRequired`` when neither is available. A token is used up.
    """
    if has_permission(user, permission, branch=branch):
        return user
    if not token:
        raise ApprovalRequired("A manager needs to approve this.")
    return use_token(user, permission, branch, token)


def use_token(user: Any, permission: str, branch: Branch, token: str) -> Any:
    from apps.accounts.models import User

    try:
        data = signing.loads(token, salt=SALT, max_age=MAX_AGE_SECONDS)
    except signing.SignatureExpired as exc:
        raise ApprovalInvalid("The approval has expired. Ask the manager again.") from exc
    except signing.BadSignature as exc:
        raise ApprovalInvalid() from exc
    if (
        data.get("c") != str(user.pk)
        or data.get("p") != permission
        or data.get("b") != str(branch.pk)
    ):
        raise ApprovalInvalid("This approval was given for something else.")
    approver = User.objects.filter(pk=data["a"], is_active=True).first()
    # The manager's rights are checked again: they may have changed in the meantime.
    if approver is None or not has_permission(approver, permission, branch=branch):
        raise ApprovalInvalid()
    if not cache.add(f"pos-approval-used:{data['n']}", 1, MAX_AGE_SECONDS * 2):
        raise ApprovalInvalid("This approval has already been used.")
    return approver
