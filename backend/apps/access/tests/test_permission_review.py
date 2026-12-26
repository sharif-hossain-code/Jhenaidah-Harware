"""Phase 10 permission review, run on every change: each API endpoint is either on the
reviewed public list or requires a signed-in staff user and a mapped permission key
that exists in the catalogue; and a signed-in user without roles is refused everywhere.
See docs/operations/SECURITY_REVIEW.md."""

from typing import Any

import pytest
from django.urls import URLPattern, URLResolver, get_resolver
from rest_framework.permissions import AllowAny, IsAuthenticated

from apps.access.catalog import DEFAULT_ROLES, PERMISSIONS
from apps.access.permissions import ActionPermission

# Reviewed: anonymous access is intended. Each is rate-limited, token-checked or public
# catalogue data (SECURITY_REVIEW.md, "Public endpoints").
PUBLIC = {
    "apps.accounts.auth_api.CsrfView",
    "apps.accounts.auth_api.LoginView",
    "apps.accounts.auth_api.PasswordResetConfirmView",
    "apps.accounts.auth_api.PasswordResetRequestView",
    "apps.core.views.LivenessView",
    "apps.core.views.ReadinessView",
    "apps.core.views.OpsCheckView",
    "apps.payments.api.SandboxCompleteView",
    "apps.payments.api.SandboxPaymentView",
    "apps.payments.api.WebhookView",
    "apps.shop.api.AccountLoginView",
    "apps.shop.api.AccountLogoutView",
    "apps.shop.api.AccountRegisterView",
    "apps.shop.api.AccountView",
    "apps.shop.api.BuyAgainView",  # refuses visitors; a shop account sees only its own orders
    "apps.shop.api.CartView",
    "apps.shop.api.CheckoutView",
    "apps.shop.api.CustomerOrderCancelView",
    "apps.shop.api.CustomerOrderPayView",
    "apps.shop.api.CustomerOrderView",
    "apps.shop.api.CustomerOrdersView",
    "apps.shop.api.QuickOrderCheckView",
    "apps.shop.api.ShopCategoriesView",
    "apps.shop.api.ShopConfigView",
    "apps.shop.api.ShopProductDetailView",
    "apps.shop.api.ShopProductRecommendationsView",
    "apps.shop.api.ShopProductsView",
    "apps.shop.api.ShopRecommendationsView",
    "apps.shop.api.ShopSitemapView",
    "apps.shop.api.TrackOrderView",
}
# Any signed-in staff user may act on their own account.
SELF_SERVICE = {
    "apps.accounts.auth_api.LogoutView",
    "apps.accounts.auth_api.MeView",
    "apps.accounts.auth_api.PasswordChangeView",
}
# The schema is governed by SPECTACULAR_SETTINGS["SERVE_PERMISSIONS"] (staff only).
SCHEMA = {
    "drf_spectacular.views.SpectacularAPIView",
    "drf_spectacular.views.SpectacularSwaggerView",
}


def api_routes() -> list[tuple[str, Any, dict[str, str] | None]]:
    out: list[tuple[str, Any, dict[str, str] | None]] = []

    def walk(patterns: list[URLPattern | URLResolver], prefix: str) -> None:
        for p in patterns:
            if isinstance(p, URLResolver):
                walk(p.url_patterns, prefix + str(p.pattern))
                continue
            cls = getattr(p.callback, "cls", None) or getattr(p.callback, "view_class", None)
            route = prefix + str(p.pattern)
            if cls is not None and route.startswith("api/v1/"):
                out.append((route, cls, getattr(p.callback, "actions", None)))

    walk(get_resolver().url_patterns, "")
    return out


def name(cls: Any) -> str:
    return f"{cls.__module__}.{cls.__name__}"


def test_every_endpoint_is_public_by_review_or_needs_a_mapped_catalogue_permission():
    problems = []
    for route, cls, actions in api_routes():
        key = name(cls)
        perms = list(getattr(cls, "permission_classes", []))
        if key in SCHEMA:
            continue
        if key in PUBLIC:
            assert AllowAny in perms, f"{key} is listed as public but is not"
            continue
        if AllowAny in perms:
            problems.append(f"{route}: {key} allows anonymous access without review")
            continue
        if IsAuthenticated not in perms:
            problems.append(f"{route}: {key} does not require sign-in")
        if key in SELF_SERVICE:
            continue
        if not any(issubclass(p, ActionPermission) for p in perms):
            problems.append(f"{route}: {key} checks no permission key")
            continue
        mapping: dict[str, str] = getattr(cls, "action_permissions", {})
        allowed = set(getattr(cls, "http_method_names", []))
        if actions:
            names = {a for m, a in actions.items() if m in allowed}
        else:
            names = {m for m in ("get", "post", "put", "patch", "delete") if hasattr(cls, m)}
        # A permission class may cover reading itself (ReturnRequestViewSet).
        if any(getattr(p, "READ_CODES", None) for p in perms):
            names -= {"list", "retrieve"}
        for action in names:
            code = mapping.get(action)
            if code is None:
                problems.append(f"{route}: {key}.{action} has no permission (always refused)")
            elif code not in PERMISSIONS:
                problems.append(f"{route}: {key}.{action} uses unknown key {code!r}")
    assert problems == []
    assert len(api_routes()) > 150  # the walk found the API


def test_default_roles_use_only_catalogue_keys():
    for role, (_, codes) in DEFAULT_ROLES.items():
        assert set(codes) <= set(PERMISSIONS), role
    # Only the owner may change roles or organization settings.
    holders = {r for r, (_, codes) in DEFAULT_ROLES.items() if "roles.manage" in codes}
    assert holders == {"Super Admin", "Business Owner"}


@pytest.mark.django_db
def test_anonymous_and_role_less_users_are_refused_on_every_staff_list(org, make_user, client_for):
    nobody = client_for(make_user("no.roles"))
    anonymous = client_for(None)
    checked = 0
    for route, cls, actions in api_routes():
        key = name(cls)
        if key in PUBLIC | SELF_SERVICE | SCHEMA or "<" in route or "(?P" in route:
            continue
        if actions is not None and actions.get("get") not in ("list", "retrieve", None):
            continue
        if actions is None and not hasattr(cls, "get"):
            continue
        path = "/" + route.replace("^", "").replace("$", "")
        if "\\" in path:
            continue
        assert anonymous.get(path).status_code in (401, 403), path
        assert nobody.get(path).status_code in (403, 405), path
        checked += 1
    assert checked > 60


def test_the_committed_permission_matrix_is_current():
    from pathlib import Path

    from apps.access.management.commands.permission_matrix import render

    doc = Path(__file__).resolve().parents[4] / "docs/operations/PERMISSIONS_MATRIX.md"
    assert doc.read_text() == render(), "Run: manage.py permission_matrix > " + str(doc)
