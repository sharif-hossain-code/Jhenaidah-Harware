"""Customer and customer-group API (the subset pricing needs in Phase 2)."""

from __future__ import annotations

from typing import Any

from django.db.models import Q, QuerySet
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers

from apps.access.permissions import current_org_id
from apps.access.viewsets import ArchiveActionsMixin, OrganizationModelViewSet, crud_permissions
from apps.core.serializers import OrganizationScopedPKField, uuid_param

from .models import Customer, CustomerGroup


def _unique_code(model: Any, serializer: Any, value: str) -> str:
    value = value.strip().upper()
    qs = model.objects.filter(
        organization_id=current_org_id(serializer.context["request"]), code__iexact=value
    )
    if serializer.instance is not None:
        qs = qs.exclude(pk=serializer.instance.pk)
    if qs.exists():
        raise serializers.ValidationError("This code is already in use.")
    return value


class CustomerGroupSerializer(serializers.ModelSerializer[CustomerGroup]):
    class Meta:
        model = CustomerGroup
        fields = ["id", "code", "name", "price_type", "created_at", "updated_at"]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_code(self, value: str) -> str:
        return _unique_code(CustomerGroup, self, value)


class CustomerSerializer(serializers.ModelSerializer[Customer]):
    group = OrganizationScopedPKField(
        queryset=CustomerGroup.objects.all(), allow_null=True, required=False
    )
    group_name = serializers.CharField(source="group.name", read_only=True, default=None)
    effective_price_type = serializers.CharField(read_only=True)

    class Meta:
        model = Customer
        fields = [
            "id", "code", "name", "name_ar", "customer_type", "group", "group_name",
            "price_type", "effective_price_type", "phone", "email", "is_active",
            "created_at", "updated_at",
        ]  # fmt: skip
        read_only_fields = ["id", "is_active", "created_at", "updated_at"]

    def validate_code(self, value: str) -> str:
        return _unique_code(Customer, self, value)


class CustomerGroupViewSet(OrganizationModelViewSet):
    queryset = CustomerGroup.objects.none()
    serializer_class = CustomerGroupSerializer
    action_permissions = crud_permissions("customers.view", "customers.manage")
    audit_prefix = "customer_group"
    pagination_class = None


@extend_schema(
    parameters=[
        OpenApiParameter("search", str, description="Code, name, Arabic name or phone"),
        OpenApiParameter("group", str),
        OpenApiParameter("is_active", bool),
    ]
)
class CustomerViewSet(ArchiveActionsMixin, OrganizationModelViewSet):
    queryset = Customer.objects.none()
    serializer_class = CustomerSerializer
    action_permissions = crud_permissions(
        "customers.view", "customers.manage",
        archive="customers.manage", unarchive="customers.manage",
    )  # fmt: skip
    audit_prefix = "customer"

    def select_related_fields(self) -> list[str]:
        return ["group"]

    def filter_list(self, qs: QuerySet[Any]) -> QuerySet[Any]:
        qs = super().filter_list(qs)
        search = (self.request.query_params.get("search") or "").strip()
        if search:
            qs = qs.filter(
                Q(code__icontains=search)
                | Q(name__icontains=search)
                | Q(name_ar__icontains=search)
                | Q(phone__icontains=search)
            )
        group = uuid_param(self.request, "group")
        if group:
            qs = qs.filter(group_id=group)
        return qs
