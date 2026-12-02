"""Warranty policies, coverage and claims (Phase 9). See ``services`` for the rules."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from django.db.models import Q, QuerySet
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response

from apps.access.permissions import ActionPermission, current_org_id
from apps.access.services import scoped_branches
from apps.catalog.models import Category, Product
from apps.core.serializers import uuid_param
from apps.organizations.models import Warehouse

from . import services
from .models import ClaimStatus, ServiceEntry, WarrantyAssignment, WarrantyClaim, WarrantyPolicy


def _name(user: Any) -> str | None:
    return (user.get_full_name() or user.username) if user else None


class WarrantyPolicySerializer(serializers.ModelSerializer[WarrantyPolicy]):
    class Meta:
        model = WarrantyPolicy
        fields = ["id", "code", "name", "duration_months", "terms", "is_active", "created_at"]
        read_only_fields = ["id", "is_active", "created_at"]


class WarrantyAssignmentSerializer(serializers.ModelSerializer[WarrantyAssignment]):
    policy_code = serializers.CharField(source="policy.code", read_only=True, default=None)
    product_name = serializers.CharField(source="product.name", read_only=True, default=None)
    category_name = serializers.CharField(source="category.name", read_only=True, default=None)

    class Meta:
        model = WarrantyAssignment
        fields = ["id", "policy", "policy_code", "product", "product_name", "category",
                  "category_name", "valid_from", "valid_to"]  # fmt: skip
        read_only_fields = fields


class AssignInputSerializer(serializers.Serializer[Any]):
    policy = serializers.UUIDField(allow_null=True)
    product = serializers.UUIDField(required=False, allow_null=True)
    category = serializers.UUIDField(required=False, allow_null=True)


@extend_schema_view(list=extend_schema(parameters=[OpenApiParameter("active", bool)]))
class WarrantyPolicyViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin,
    viewsets.GenericViewSet[WarrantyPolicy],
):  # fmt: skip
    """Policies never change once created; a product moves to a new policy instead."""

    permission_classes = [IsAuthenticated, ActionPermission]
    action_permissions = {
        "list": "warranty.view", "retrieve": "warranty.view", "create": "warranty.policy",
        "archive": "warranty.policy", "assign": "warranty.policy",
        "assignments": "warranty.view",
    }  # fmt: skip
    organization_wide_actions = {"create", "archive", "assign"}
    serializer_class = WarrantyPolicySerializer
    queryset = WarrantyPolicy.objects.none()

    def get_queryset(self) -> QuerySet[WarrantyPolicy]:
        qs = WarrantyPolicy.objects.filter(organization_id=current_org_id(self.request))
        if self.action == "list" and self.request.query_params.get("active") == "true":
            qs = qs.filter(is_active=True)
        return qs

    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        data = WarrantyPolicySerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        policy = services.create_policy(
            current_org_id(request), user=request.user, code=v["code"], name=v["name"],
            duration_months=v["duration_months"], terms=v["terms"], request=request,
        )  # fmt: skip
        return Response(WarrantyPolicySerializer(policy).data, status=201)

    @extend_schema(request=None, responses={200: WarrantyPolicySerializer})
    @action(detail=True, methods=["post"])
    def archive(self, request: Request, pk: Any = None) -> Response:
        """New assignments cannot use an archived policy; past sales keep it."""
        policy = self.get_object()
        policy.is_active = False
        policy.save(update_fields=["is_active", "updated_at"])
        return Response(WarrantyPolicySerializer(policy).data)

    @extend_schema(request=AssignInputSerializer, responses={201: WarrantyAssignmentSerializer})
    @action(detail=False, methods=["post"])
    def assign(self, request: Request) -> Response:
        """From now on, cover a product or a category with a policy (or with none)."""
        data = AssignInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        org = current_org_id(request)
        policy = (
            WarrantyPolicy.objects.filter(organization_id=org, pk=v["policy"]).first()
            if v["policy"] else None
        )  # fmt: skip
        if v["policy"] and policy is None:
            raise services.WarrantyError("Policy not found.", "not_found")
        product = (
            Product.objects.filter(organization_id=org, pk=v.get("product")).first()
            if v.get("product")
            else None
        )
        category = (
            Category.objects.filter(organization_id=org, pk=v.get("category")).first()
            if v.get("category")
            else None
        )
        if (v.get("product") and product is None) or (v.get("category") and category is None):
            raise services.WarrantyError("Product or category not found.", "not_found")
        row = services.assign(org, user=request.user, policy=policy, product=product,
                              category=category, request=request)  # fmt: skip
        return Response(WarrantyAssignmentSerializer(row).data, status=201)

    @extend_schema(
        parameters=[OpenApiParameter("product", str), OpenApiParameter("category", str)],
        responses={200: WarrantyAssignmentSerializer(many=True)},
    )
    @action(detail=False, methods=["get"])
    def assignments(self, request: Request) -> Response:
        """Coverage history, newest first; current ones have no end."""
        qs = WarrantyAssignment.objects.filter(
            organization_id=current_org_id(request)
        ).select_related("policy", "product", "category")
        for name in ("product", "category"):
            value = uuid_param(request, name)
            if value:
                qs = qs.filter(**{f"{name}_id": value})
        return Response(WarrantyAssignmentSerializer(qs[:200], many=True).data)


class ServiceEntrySerializer(serializers.ModelSerializer[ServiceEntry]):
    recorded_by_name = serializers.SerializerMethodField()
    status_label = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = ServiceEntry
        fields = ["id", "action", "status", "status_label", "note", "recorded_by_name",
                  "created_at"]  # fmt: skip
        read_only_fields = fields

    def get_recorded_by_name(self, obj: ServiceEntry) -> str | None:
        return _name(obj.recorded_by)


class WarrantyClaimSerializer(serializers.ModelSerializer[WarrantyClaim]):
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    source_type_label = serializers.CharField(source="get_source_type_display", read_only=True)
    branch_code = serializers.CharField(source="branch.code", read_only=True)
    sku = serializers.CharField(source="variant.sku", read_only=True)
    description = serializers.CharField(source="variant.display_name", read_only=True)
    serial_number = serializers.CharField(source="serial.serial", read_only=True, default=None)
    decided_by_name = serializers.SerializerMethodField()
    created_by_name = serializers.SerializerMethodField()
    replacement_warehouse_code = serializers.CharField(
        source="replacement_warehouse.code", read_only=True, default=None
    )
    history = ServiceEntrySerializer(many=True, read_only=True)

    class Meta:
        model = WarrantyClaim
        fields = ["id", "number", "branch", "branch_code", "status", "status_label",
                  "source_type", "source_type_label", "source_number", "variant", "sku",
                  "description", "serial_number", "quantity", "customer_name",
                  "customer_phone", "problem", "purchased_on", "warranty_ends_on", "policy",
                  "policy_snapshot", "inspection_note", "decision_reason", "decided_by_name",
                  "decided_at", "replacement_warehouse_code", "replacement_serial",
                  "completed_at", "created_by_name", "created_at", "history"]  # fmt: skip
        read_only_fields = fields

    def get_decided_by_name(self, obj: WarrantyClaim) -> str | None:
        return _name(obj.decided_by)

    def get_created_by_name(self, obj: WarrantyClaim) -> str | None:
        return _name(obj.created_by)


class CoverageLineSerializer(serializers.Serializer[Any]):
    source_type = serializers.CharField()
    line = serializers.UUIDField()
    source_number = serializers.CharField()
    branch_code = serializers.CharField()
    sku = serializers.CharField()
    description = serializers.CharField()
    tracking = serializers.CharField()
    serials = serializers.ListField(child=serializers.CharField())
    customer_name = serializers.CharField()
    purchased_on = serializers.DateField()
    policy_code = serializers.CharField(allow_null=True)
    policy_name = serializers.CharField(allow_null=True)
    warranty_ends_on = serializers.DateField(allow_null=True)
    covered = serializers.BooleanField()
    claimable = serializers.DecimalField(max_digits=18, decimal_places=4)


class ClaimInputSerializer(serializers.Serializer[Any]):
    source_number = serializers.CharField(max_length=40)
    line = serializers.UUIDField()
    quantity = serializers.DecimalField(max_digits=18, decimal_places=4, default=Decimal(1))
    serial = serializers.CharField(required=False, allow_blank=True, max_length=80)
    problem = serializers.CharField()
    customer_name = serializers.CharField(required=False, allow_blank=True, max_length=200)
    customer_phone = serializers.CharField(required=False, allow_blank=True, max_length=30)


class NoteInputSerializer(serializers.Serializer[Any]):
    note = serializers.CharField(required=False, allow_blank=True)


class DecideInputSerializer(serializers.Serializer[Any]):
    decision = serializers.ChoiceField(choices=["repair", "replace", "reject"])
    reason = serializers.CharField(required=False, allow_blank=True, max_length=300)


class CompleteInputSerializer(serializers.Serializer[Any]):
    note = serializers.CharField(required=False, allow_blank=True)
    warehouse = serializers.UUIDField(required=False, allow_null=True)
    serial = serializers.CharField(required=False, allow_blank=True, max_length=80)


def _coverage_rows(sources: list[services.Source]) -> list[dict[str, Any]]:
    rows = []
    for s in sources:
        info = services.coverage(s)
        policy = info["policy"]
        rows.append({
            "source_type": s.type, "line": s.line.pk, "source_number": s.number,
            "branch_code": s.branch.code, "sku": s.variant.sku, "description": s.description,
            "tracking": s.variant.product.tracking, "serials": s.serials,
            "customer_name": s.customer_name, "purchased_on": info["purchased_on"],
            "policy_code": policy.code if policy else None,
            "policy_name": policy.name if policy else None,
            "warranty_ends_on": info["warranty_ends_on"], "covered": info["covered"],
            "claimable": info["claimable"],
        })  # fmt: skip
    return rows


@extend_schema_view(list=extend_schema(parameters=[
    OpenApiParameter("status", str), OpenApiParameter("search", str),
]))  # fmt: skip
class WarrantyClaimViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet[WarrantyClaim]
):
    permission_classes = [IsAuthenticated, ActionPermission]
    action_permissions = {
        "list": "warranty.view", "retrieve": "warranty.view", "coverage": "warranty.view",
        "create": "warranty.claim", "inspect": "warranty.claim", "note": "warranty.claim",
        "decide": "warranty.approve", "complete": "warranty.claim",
    }  # fmt: skip
    serializer_class = WarrantyClaimSerializer
    queryset = WarrantyClaim.objects.none()

    def get_queryset(self) -> QuerySet[WarrantyClaim]:
        qs = (
            WarrantyClaim.objects.filter(
                organization_id=current_org_id(self.request),
                branch_id__in=scoped_branches(self.request.user, "warranty.view").values("id"),
            )
            .select_related(
                "branch",
                "variant__product",
                "serial",
                "decided_by",
                "created_by",
                "replacement_warehouse",
            )  # fmt: skip
            .prefetch_related("history__recorded_by")
        )
        if self.action == "list":
            params = self.request.query_params
            status_ = params.get("status")
            if status_ == "open":
                qs = qs.exclude(status=ClaimStatus.COMPLETED)
            elif status_:
                qs = qs.filter(status=status_)
            search = (params.get("search") or "").strip()
            if search:
                qs = qs.filter(Q(number__icontains=search) | Q(source_number__icontains=search)
                               | Q(customer_name__icontains=search)
                               | Q(serial__serial__iexact=search)
                               | Q(variant__sku__iexact=search))  # fmt: skip
        return qs

    def _respond(self, claim: WarrantyClaim, code: int = 200) -> Response:
        return Response(WarrantyClaimSerializer(self.get_queryset().get(pk=claim.pk)).data,
                        status=code)  # fmt: skip

    @extend_schema(
        parameters=[OpenApiParameter("number", str, required=True)],
        responses={200: CoverageLineSerializer(many=True)},
    )
    @action(detail=False, methods=["get"])
    def coverage(self, request: Request) -> Response:
        """The lines of a till receipt, online order or invoice with their warranty."""
        number = (request.query_params.get("number") or "").strip()
        if not number:
            return Response([])
        sources = services.find_sources(current_org_id(request), request.user, number)
        return Response(CoverageLineSerializer(_coverage_rows(sources), many=True).data)

    @extend_schema(request=ClaimInputSerializer, responses={201: WarrantyClaimSerializer})
    def create(self, request: Request) -> Response:
        data = ClaimInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        sources = services.find_sources(current_org_id(request), request.user, v["source_number"])
        source = next((s for s in sources if s.line.pk == v["line"]), None)
        if source is None:
            raise services.WarrantyError("That item is not on this sale.", "invalid_line")
        claim = services.create_claim(
            source, user=request.user, quantity=v["quantity"], problem=v["problem"],
            serial=v.get("serial", ""), customer_name=v.get("customer_name", ""),
            customer_phone=v.get("customer_phone", ""), request=request,
        )  # fmt: skip
        return self._respond(claim, 201)

    @extend_schema(request=NoteInputSerializer, responses={200: WarrantyClaimSerializer})
    @action(detail=True, methods=["post"])
    def inspect(self, request: Request, pk: Any = None) -> Response:
        data = NoteInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        return self._respond(services.inspect(self.get_object(), user=request.user,
                                              note=data.validated_data.get("note", ""),
                                              request=request))  # fmt: skip

    @extend_schema(request=NoteInputSerializer, responses={200: WarrantyClaimSerializer})
    @action(detail=True, methods=["post"])
    def note(self, request: Request, pk: Any = None) -> Response:
        data = NoteInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        note = data.validated_data.get("note", "")
        return self._respond(services.add_note(self.get_object(), user=request.user, note=note))

    @extend_schema(request=DecideInputSerializer, responses={200: WarrantyClaimSerializer})
    @action(detail=True, methods=["post"])
    def decide(self, request: Request, pk: Any = None) -> Response:
        data = DecideInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        return self._respond(services.decide(self.get_object(), user=request.user,
                                             decision=v["decision"], reason=v.get("reason", ""),
                                             request=request))  # fmt: skip

    @extend_schema(request=CompleteInputSerializer, responses={200: WarrantyClaimSerializer})
    @action(detail=True, methods=["post"])
    def complete(self, request: Request, pk: Any = None) -> Response:
        data = CompleteInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        warehouse = None
        if v.get("warehouse"):
            warehouse = Warehouse.objects.filter(organization_id=current_org_id(request),
                                                 pk=v["warehouse"]).first()  # fmt: skip
            if warehouse is None:
                raise services.WarrantyError("Warehouse not found.", "not_found")
        return self._respond(services.complete(
            self.get_object(), user=request.user, note=v.get("note", ""), warehouse=warehouse,
            serial=v.get("serial", ""), request=request,
        ))  # fmt: skip
