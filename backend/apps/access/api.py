from __future__ import annotations

from typing import Any

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import QuerySet
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response

from apps.audit.services import record_event
from apps.core.serializers import OrganizationScopedPKField
from apps.organizations.models import Branch, Warehouse

from .models import Permission, Role, RoleAssignment, ScopeType
from .permissions import ActionPermission, current_org_id
from .services import clear_cached_grants, organization_wide_codes

User = get_user_model()


class PermissionSerializer(serializers.ModelSerializer[Permission]):
    class Meta:
        model = Permission
        fields = ["code", "module", "description"]


class RoleSerializer(serializers.ModelSerializer[Role]):
    permissions = serializers.SlugRelatedField(
        many=True, slug_field="code", queryset=Permission.objects.all()
    )
    assignment_count = serializers.IntegerField(read_only=True, required=False)

    class Meta:
        model = Role
        fields = [
            "id", "name", "description", "is_system", "permissions", "assignment_count",
            "created_at", "updated_at",
        ]  # fmt: skip
        read_only_fields = ["id", "is_system", "created_at", "updated_at"]

    def validate_name(self, value: str) -> str:
        value = value.strip()
        if self.instance is not None and self.instance.is_system and value != self.instance.name:
            raise serializers.ValidationError("System role names cannot be changed.")
        org_id = current_org_id(self.context["request"])
        qs = Role.objects.filter(organization_id=org_id, name__iexact=value)
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("A role with this name already exists.")
        return value


def ensure_no_escalation(actor: Any, codes: set[str]) -> None:
    """Nobody can grant permissions they do not hold organization-wide themselves."""
    missing = codes - set(organization_wide_codes(actor))
    if missing:
        raise PermissionDenied(
            "You cannot grant permissions you do not hold: " + ", ".join(sorted(missing))
        )


class PermissionViewSet(mixins.ListModelMixin, viewsets.GenericViewSet[Permission]):
    serializer_class = PermissionSerializer
    queryset = Permission.objects.all()
    pagination_class = None
    permission_classes = [IsAuthenticated, ActionPermission]
    action_permissions = {"list": "roles.view"}
    organization_wide_actions = {"list"}


class RoleViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet[Role],
):
    serializer_class = RoleSerializer
    queryset = Role.objects.none()  # for schema generation; see get_queryset
    pagination_class = None
    permission_classes = [IsAuthenticated, ActionPermission]
    action_permissions = {
        "list": "roles.view",
        "retrieve": "roles.view",
        "create": "roles.manage",
        "update": "roles.manage",
        "partial_update": "roles.manage",
    }
    organization_wide_actions = set(action_permissions)

    def get_queryset(self) -> QuerySet[Role]:
        from django.db.models import Count

        return (
            Role.objects.filter(organization_id=current_org_id(self.request))
            .annotate(assignment_count=Count("assignments"))
            .prefetch_related("permissions")
        )

    def perform_create(self, serializer: Any) -> None:
        codes = {p.code for p in serializer.validated_data.get("permissions", [])}
        ensure_no_escalation(self.request.user, codes)
        role = serializer.save(organization_id=current_org_id(self.request))
        record_event(
            "role.created", actor=self.request.user, entity=role, request=self.request,
            metadata={"name": role.name, "permissions": sorted(codes)},
        )  # fmt: skip

    def perform_update(self, serializer: Any) -> None:
        role: Role = serializer.instance
        before = {p.code for p in role.permissions.all()}
        if "permissions" in serializer.validated_data:
            after = {p.code for p in serializer.validated_data["permissions"]}
            # Only the permissions being added need to be held by the editor.
            ensure_no_escalation(self.request.user, after - before)
        else:
            after = before
        role = serializer.save()
        record_event(
            "role.updated", actor=self.request.user, entity=role, request=self.request,
            metadata={
                "name": role.name,
                "permissions_added": sorted(after - before),
                "permissions_removed": sorted(before - after),
            },
        )  # fmt: skip


class RoleAssignmentSerializer(serializers.ModelSerializer[RoleAssignment]):
    role = OrganizationScopedPKField(queryset=Role.objects.all())
    branch = OrganizationScopedPKField(
        queryset=Branch.objects.all(), allow_null=True, required=False
    )
    warehouse = OrganizationScopedPKField(
        queryset=Warehouse.objects.all(), allow_null=True, required=False
    )
    role_name = serializers.CharField(source="role.name", read_only=True)
    branch_name = serializers.CharField(source="branch.name", read_only=True, default=None)
    warehouse_name = serializers.CharField(source="warehouse.name", read_only=True, default=None)

    class Meta:
        model = RoleAssignment
        fields = [
            "id", "role", "role_name", "scope_type", "branch", "branch_name",
            "warehouse", "warehouse_name", "created_at",
        ]  # fmt: skip
        read_only_fields = ["id", "created_at"]

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        scope = attrs["scope_type"]
        branch, warehouse = attrs.get("branch"), attrs.get("warehouse")
        if scope == ScopeType.ORGANIZATION and (branch or warehouse):
            raise serializers.ValidationError("Organization scope takes no branch or warehouse.")
        if scope == ScopeType.BRANCH and (branch is None or warehouse is not None):
            raise serializers.ValidationError({"branch": "Branch scope requires a branch only."})
        if scope == ScopeType.WAREHOUSE and (warehouse is None or branch is not None):
            raise serializers.ValidationError(
                {"warehouse": "Warehouse scope requires a warehouse only."}
            )
        user = self.context["target_user"]
        exists = RoleAssignment.objects.filter(
            user=user, role=attrs["role"], scope_type=scope, branch=branch, warehouse=warehouse
        ).exists()
        if exists:
            raise serializers.ValidationError("This assignment already exists.")
        return attrs


class UserRoleAssignmentViewSet(
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet[RoleAssignment],
):
    """``/users/{user_id}/role-assignments/``"""

    serializer_class = RoleAssignmentSerializer
    queryset = RoleAssignment.objects.none()  # for schema generation; see get_queryset
    pagination_class = None
    permission_classes = [IsAuthenticated, ActionPermission]
    action_permissions = {
        "list": "users.view",
        "create": "users.manage",
        "destroy": "users.manage",
    }
    organization_wide_actions = set(action_permissions)

    def target_user(self) -> Any:
        from django.shortcuts import get_object_or_404

        return get_object_or_404(
            User, pk=self.kwargs["user_pk"], organization_id=current_org_id(self.request)
        )

    def get_queryset(self) -> QuerySet[RoleAssignment]:
        return RoleAssignment.objects.filter(user=self.target_user()).select_related(
            "role", "branch", "warehouse"
        )

    def get_serializer_context(self) -> dict[str, Any]:
        context = super().get_serializer_context()
        if self.action == "create":
            context["target_user"] = self.target_user()
        return context

    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        role: Role = serializer.validated_data["role"]
        ensure_no_escalation(request.user, {p.code for p in role.permissions.all()})
        target = serializer.context["target_user"]
        with transaction.atomic():
            assignment = serializer.save(user=target)
            record_event(
                "role_assignment.created", actor=request.user, entity=assignment,
                branch_id=assignment.branch_id, request=request,
                metadata={"user": target.username, **_describe(assignment)},
            )  # fmt: skip
        clear_cached_grants(target)
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    def perform_destroy(self, instance: RoleAssignment) -> None:
        ensure_no_escalation(self.request.user, {p.code for p in instance.role.permissions.all()})
        with transaction.atomic():
            record_event(
                "role_assignment.deleted", actor=self.request.user, entity=instance,
                branch_id=instance.branch_id, request=self.request,
                metadata={"user": instance.user.username, **_describe(instance)},
            )  # fmt: skip
            instance.delete()
        clear_cached_grants(instance.user)


def _describe(assignment: RoleAssignment) -> dict[str, Any]:
    return {
        "role": assignment.role.name,
        "scope_type": assignment.scope_type,
        "branch": str(assignment.branch_id) if assignment.branch_id else None,
        "warehouse": str(assignment.warehouse_id) if assignment.warehouse_id else None,
    }
