from django.urls import URLPattern, URLResolver, include, path
from rest_framework.routers import DefaultRouter

from apps.access.api import PermissionViewSet, RoleViewSet, UserRoleAssignmentViewSet
from apps.accounts import auth_api
from apps.accounts.api import UserViewSet
from apps.audit.api import AuditEventViewSet
from apps.organizations.api import (
    BranchViewSet,
    OrganizationView,
    StockLocationViewSet,
    WarehouseViewSet,
)

router = DefaultRouter(trailing_slash=True)
router.include_root_view = False
router.register("branches", BranchViewSet, basename="branch")
router.register("warehouses", WarehouseViewSet, basename="warehouse")
router.register("stock-locations", StockLocationViewSet, basename="stock-location")
router.register("permissions", PermissionViewSet, basename="permission")
router.register("roles", RoleViewSet, basename="role")
router.register("users", UserViewSet, basename="user")
router.register("audit-events", AuditEventViewSet, basename="audit-event")

assignment_list = UserRoleAssignmentViewSet.as_view({"get": "list", "post": "create"})
assignment_detail = UserRoleAssignmentViewSet.as_view({"delete": "destroy"})

auth_patterns = [
    path("csrf/", auth_api.CsrfView.as_view(), name="auth-csrf"),
    path("login/", auth_api.LoginView.as_view(), name="auth-login"),
    path("logout/", auth_api.LogoutView.as_view(), name="auth-logout"),
    path("me/", auth_api.MeView.as_view(), name="auth-me"),
    path("password/change/", auth_api.PasswordChangeView.as_view(), name="auth-password-change"),
    path(
        "password/reset/", auth_api.PasswordResetRequestView.as_view(), name="auth-password-reset"
    ),
    path(
        "password/reset/confirm/",
        auth_api.PasswordResetConfirmView.as_view(),
        name="auth-password-reset-confirm",
    ),
]

urlpatterns: list[URLPattern | URLResolver] = [
    path("auth/", include(auth_patterns)),
    path("organization/", OrganizationView.as_view(), name="organization"),
    path(
        "users/<uuid:user_pk>/role-assignments/",
        assignment_list,
        name="user-role-assignment-list",
    ),
    path(
        "users/<uuid:user_pk>/role-assignments/<uuid:pk>/",
        assignment_detail,
        name="user-role-assignment-detail",
    ),
    *router.urls,
]
