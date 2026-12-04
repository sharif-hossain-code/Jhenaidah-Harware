from __future__ import annotations

from typing import Any

from django.db.models import QuerySet
from rest_framework import mixins, serializers, viewsets
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.permissions import ActionPermission, current_org_id, require_scope
from apps.access.services import has_permission, scoped_branches, scoped_warehouses
from apps.audit.services import diff, record_event
from apps.core.serializers import OrganizationScopedPKField, uuid_param

from .models import Branch, Organization, StockLocation, Warehouse

# --- Serializers -------------------------------------------------------------


class OrganizationSerializer(serializers.ModelSerializer[Organization]):
    class Meta:
        model = Organization
        fields = ["id", "name", "name_ar", "slug", "country", "currency", "time_zone", "is_active"]
        read_only_fields = ["id", "slug", "is_active"]


def _unique_code(model: Any, value: str, instance: Any, **scope: Any) -> str:
    value = value.strip().upper()
    qs = model.objects.filter(code__iexact=value, **scope)
    if instance is not None:
        qs = qs.exclude(pk=instance.pk)
    if qs.exists():
        raise serializers.ValidationError("This code is already in use.")
    return value


class BranchSerializer(serializers.ModelSerializer[Branch]):
    class Meta:
        model = Branch
        fields = [
            "id", "code", "name", "name_ar", "phone", "email", "address", "address_ar",
            "receipt_footer", "receipt_footer_ar", "is_active", "created_at", "updated_at",
        ]  # fmt: skip
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_code(self, value: str) -> str:
        org_id = current_org_id(self.context["request"])
        return _unique_code(Branch, value, self.instance, organization_id=org_id)


class WarehouseSerializer(serializers.ModelSerializer[Warehouse]):
    branch = OrganizationScopedPKField(
        queryset=Branch.objects.all(), allow_null=True, required=False
    )

    class Meta:
        model = Warehouse
        fields = [
            "id", "code", "name", "name_ar", "branch", "address", "is_active",
            "created_at", "updated_at",
        ]  # fmt: skip
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_code(self, value: str) -> str:
        org_id = current_org_id(self.context["request"])
        return _unique_code(Warehouse, value, self.instance, organization_id=org_id)


class StockLocationSerializer(serializers.ModelSerializer[StockLocation]):
    warehouse = OrganizationScopedPKField(queryset=Warehouse.objects.all())

    class Meta:
        model = StockLocation
        fields = ["id", "warehouse", "code", "name", "is_active", "created_at", "updated_at"]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        warehouse = attrs.get("warehouse") or getattr(self.instance, "warehouse", None)
        if (
            self.instance is not None
            and "warehouse" in attrs
            and attrs["warehouse"] != self.instance.warehouse
        ):
            raise serializers.ValidationError(
                {"warehouse": "A location cannot be moved to another warehouse."}
            )
        if "code" in attrs:
            attrs["code"] = _unique_code(
                StockLocation, attrs["code"], self.instance, warehouse=warehouse
            )
        return attrs


# --- Views -------------------------------------------------------------------


class OrganizationView(APIView):
    """The caller's own organization. There is no endpoint that lists organizations."""

    permission_classes = [IsAuthenticated, ActionPermission]
    action_permissions = {"get": "organization.view", "patch": "organization.manage"}
    organization_wide_actions = {"patch"}
    serializer_class = OrganizationSerializer

    def get(self, request: Request) -> Response:
        user: Any = request.user
        return Response(OrganizationSerializer(user.organization).data)

    def patch(self, request: Request) -> Response:
        user: Any = request.user
        org = user.organization
        before = OrganizationSerializer(org).data
        serializer = OrganizationSerializer(org, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        record_event(
            "organization.updated", actor=request.user, entity=org, request=request,
            metadata={"changes": diff(before, serializer.data)},
        )  # fmt: skip
        return Response(serializer.data)


class _AuditedWriteMixin:
    """Records ``<prefix>.created`` / ``<prefix>.updated`` audit events."""

    audit_prefix = ""
    request: Any

    def _branch_id_of(self, obj: Any) -> Any:
        return None

    def perform_create(self, serializer: Any) -> None:
        self.authorize_write(serializer.validated_data, None)
        obj = serializer.save(**self.extra_save_kwargs())
        record_event(
            f"{self.audit_prefix}.created", actor=self.request.user, entity=obj,
            branch_id=self._branch_id_of(obj), request=self.request,
            metadata={"values": serializer.data},
        )  # fmt: skip

    def perform_update(self, serializer: Any) -> None:
        self.authorize_write(serializer.validated_data, serializer.instance)
        before = type(serializer)(serializer.instance).data
        obj = serializer.save()
        record_event(
            f"{self.audit_prefix}.updated", actor=self.request.user, entity=obj,
            branch_id=self._branch_id_of(obj), request=self.request,
            metadata={"changes": diff(before, serializer.data)},
        )  # fmt: skip

    def extra_save_kwargs(self) -> dict[str, Any]:
        return {}

    def authorize_write(self, data: dict[str, Any], instance: Any) -> None:
        return None


_RW_ACTIONS = ["list", "retrieve", "create", "update", "partial_update"]


class BranchViewSet(
    _AuditedWriteMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet[Branch],
):
    """Branches are archived with ``is_active=false``, never deleted."""

    serializer_class = BranchSerializer
    queryset = Branch.objects.none()  # for schema generation; see get_queryset
    permission_classes = [IsAuthenticated, ActionPermission]
    action_permissions = {
        "list": "branches.view",
        "retrieve": "branches.view",
        "create": "branches.manage",
        "update": "branches.manage",
        "partial_update": "branches.manage",
    }
    organization_wide_actions = {"create"}
    audit_prefix = "branch"

    def get_queryset(self) -> QuerySet[Branch]:
        code = self.action_permissions.get(self.action or "", "branches.view")
        qs = scoped_branches(self.request.user, code)
        active = self.request.query_params.get("is_active")
        if active in ("true", "false"):
            qs = qs.filter(is_active=active == "true")
        return qs

    def _branch_id_of(self, obj: Any) -> Any:
        return obj.pk

    def extra_save_kwargs(self) -> dict[str, Any]:
        return {"organization_id": current_org_id(self.request)}


class WarehouseViewSet(
    _AuditedWriteMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet[Warehouse],
):
    serializer_class = WarehouseSerializer
    queryset = Warehouse.objects.none()  # for schema generation; see get_queryset
    permission_classes = [IsAuthenticated, ActionPermission]
    action_permissions = {
        "list": "warehouses.view",
        "retrieve": "warehouses.view",
        "create": "warehouses.manage",
        "update": "warehouses.manage",
        "partial_update": "warehouses.manage",
    }
    audit_prefix = "warehouse"

    def get_queryset(self) -> QuerySet[Warehouse]:
        code = self.action_permissions.get(self.action or "", "warehouses.view")
        qs = scoped_warehouses(self.request.user, code).select_related("branch")
        branch = uuid_param(self.request, "branch")
        if branch:
            qs = qs.filter(branch_id=branch)
        return qs

    def _branch_id_of(self, obj: Any) -> Any:
        return obj.branch_id

    def extra_save_kwargs(self) -> dict[str, Any]:
        return {"organization_id": current_org_id(self.request)}

    def authorize_write(self, data: dict[str, Any], instance: Any) -> None:
        # The (new) branch must be within the caller's warehouses.manage scope.
        # Warehouses without a branch need an organization-wide grant.
        target = data["branch"] if "branch" in data else getattr(instance, "branch", None)
        user = self.request.user
        if target is None:
            if not has_permission(user, "warehouses.manage"):
                raise PermissionDenied(
                    "Only organization-wide managers can manage central warehouses."
                )
        else:
            require_scope(user, "warehouses.manage", branch=target)


class StockLocationViewSet(
    _AuditedWriteMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet[StockLocation],
):
    serializer_class = StockLocationSerializer
    queryset = StockLocation.objects.none()  # for schema generation; see get_queryset
    permission_classes = [IsAuthenticated, ActionPermission]
    action_permissions = {
        "list": "warehouses.view",
        "retrieve": "warehouses.view",
        "create": "warehouses.manage",
        "update": "warehouses.manage",
        "partial_update": "warehouses.manage",
    }
    audit_prefix = "stock_location"

    def get_queryset(self) -> QuerySet[StockLocation]:
        code = self.action_permissions.get(self.action or "", "warehouses.view")
        warehouses = scoped_warehouses(self.request.user, code)
        qs = StockLocation.objects.filter(warehouse__in=warehouses).select_related("warehouse")
        warehouse = uuid_param(self.request, "warehouse")
        if warehouse:
            qs = qs.filter(warehouse_id=warehouse)
        return qs

    def _branch_id_of(self, obj: Any) -> Any:
        return obj.warehouse.branch_id

    def authorize_write(self, data: dict[str, Any], instance: Any) -> None:
        warehouse = data.get("warehouse") or instance.warehouse
        require_scope(self.request.user, "warehouses.manage", warehouse=warehouse)
