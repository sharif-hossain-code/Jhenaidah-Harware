"""Staff API for fulfilment and delivery (Phase 6).

Scope: pick lists and deliveries belong to the warehouse that fulfils the order, so
permissions are checked there (a branch grant covers its warehouses). A driver with
``deliveries.deliver`` anywhere may also act on the deliveries assigned to them.
Proof-of-delivery files are only streamed by ``proof`` after the same check.
"""

from __future__ import annotations

import datetime
import json
from decimal import Decimal, InvalidOperation
from typing import Any

from django.db.models import Count, Prefetch, Q, QuerySet, Sum
from django.http import FileResponse
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_field
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.permissions import ActionPermission, current_org_id, require_scope
from apps.access.services import (
    has_permission,
    has_permission_anywhere,
    scoped_branches,
    scoped_warehouses,
)
from apps.accounts.models import User
from apps.audit.services import record_event
from apps.core.serializers import OrganizationScopedPKField, uuid_param
from apps.organizations.models import Branch
from apps.shop.models import (
    FulfilmentMethod,
    FulfilmentStatus,
    OnlineOrder,
    OrderPaymentStatus,
    OrderStatus,
)

from . import services
from .models import (
    OPEN_DELIVERY_STATUSES,
    Delivery,
    DeliveryEvent,
    DeliveryLine,
    DeliverySlot,
    DeliveryStatus,
    DeliveryZone,
    Driver,
    FailureReason,
    PickList,
    PickListLine,
    PickListStatus,
    Vehicle,
)


def _name(user: Any) -> str | None:
    return None if user is None else (user.get_full_name() or user.get_username())


def visible_to(
    user: Any, *codes: str, warehouse: str = "warehouse", branch: str = "order__branch"
) -> Q:
    """Rows whose warehouse, or whose order's branch, the user holds any of ``codes``
    in. ``warehouse`` and ``branch`` name the lookups to filter on."""
    warehouses = scoped_warehouses(user, codes[0]).values("id")
    branches = scoped_branches(user, codes[0]).values("id")
    for code in codes[1:]:
        warehouses = warehouses.union(scoped_warehouses(user, code).values("id"))
        branches = branches.union(scoped_branches(user, code).values("id"))
    return Q(**{f"{warehouse}__in": warehouses}) | Q(**{f"{branch}__in": branches})


def allowed(user: Any, code: str, *, warehouse: Any, branch: Any) -> bool:
    """``code`` in the warehouse that fulfils the order, or in the order's branch."""
    return has_permission(user, code, warehouse=warehouse) or has_permission(
        user, code, branch=branch
    )


def require_allowed(user: Any, code: str, *, warehouse: Any, branch: Any) -> None:
    if not allowed(user, code, warehouse=warehouse, branch=branch):
        raise PermissionDenied("You do not have permission for this branch or warehouse.")


def _decimal(value: Any, field: str) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise serializers.ValidationError({field: "Enter a number."}) from exc
    if not result.is_finite():
        raise serializers.ValidationError({field: "Enter a number."})
    return result


def _quantity_map(raw: Any, field: str) -> dict[str, Decimal] | None:
    """``{"<line id>": "2.5"}``, sent as JSON or (in multipart forms) a JSON string."""
    if raw in (None, ""):
        return None
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError as exc:
            raise serializers.ValidationError({field: "Send an object of quantities."}) from exc
    if not isinstance(raw, dict):
        raise serializers.ValidationError({field: "Send an object of quantities."})
    return {str(k): _decimal(v, field) for k, v in raw.items()}


# --- Zones, drivers, vehicles --------------------------------------------------------


class DeliveryZoneSerializer(serializers.ModelSerializer[DeliveryZone]):
    class Meta:
        model = DeliveryZone
        fields = [
            "id",
            "code",
            "name",
            "name_ar",
            "areas",
            "areas_ar",
            "base_fee",
            "free_over",
            "heavy_over_kg",
            "heavy_fee",
            "sort_order",
            "is_active",
        ]

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        for name in ("base_fee", "heavy_fee", "free_over", "heavy_over_kg"):
            value = attrs.get(name)
            if value is not None and value < 0:
                raise serializers.ValidationError({name: "Must not be negative."})
        code = attrs.get("code")
        if code:
            org = current_org_id(self.context["request"])
            clash = DeliveryZone.objects.filter(organization_id=org, code__iexact=code)
            if self.instance is not None:
                clash = clash.exclude(pk=self.instance.pk)
            if clash.exists():
                raise serializers.ValidationError({"code": "Another zone uses this code."})
        return attrs


class _AuditedCrud:
    entity_name = ""

    def _audit(self, verb: str, obj: Any, branch_id: Any = None) -> None:
        request: Request = self.request  # type: ignore[attr-defined]
        record_event(
            f"{self.entity_name}.{verb}",
            actor=request.user,
            organization_id=obj.organization_id,
            branch_id=branch_id,
            entity=obj,
            request=request,
            metadata={"label": str(obj)},
        )


class DeliveryZoneViewSet(
    _AuditedCrud,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet[DeliveryZone],
):
    """Delivery zones apply to the whole store, so changing them needs an
    organization-wide grant."""

    permission_classes = [IsAuthenticated, ActionPermission]
    action_permissions = {
        "list": "deliveries.view",
        "retrieve": "deliveries.view",
        "create": "deliveries.manage",
        "update": "deliveries.manage",
        "partial_update": "deliveries.manage",
    }
    organization_wide_actions = {"create", "update", "partial_update"}
    serializer_class = DeliveryZoneSerializer
    queryset = DeliveryZone.objects.none()
    http_method_names = ["get", "post", "patch", "head", "options"]
    entity_name = "delivery_zone"

    def get_queryset(self) -> QuerySet[DeliveryZone]:
        return DeliveryZone.objects.filter(organization_id=current_org_id(self.request))

    def perform_create(self, serializer: Any) -> None:
        self._audit("created", serializer.save(organization_id=current_org_id(self.request)))

    def perform_update(self, serializer: Any) -> None:
        self._audit("updated", serializer.save())


class DriverSerializer(serializers.ModelSerializer[Driver]):
    branch = OrganizationScopedPKField(queryset=Branch.objects.all())
    branch_code = serializers.CharField(source="branch.code", read_only=True)
    user = OrganizationScopedPKField(
        queryset=User.objects.filter(is_active=True), allow_null=True, required=False
    )
    username = serializers.CharField(source="user.username", read_only=True, allow_null=True)

    class Meta:
        model = Driver
        fields = [
            "id",
            "name",
            "phone",
            "licence_number",
            "branch",
            "branch_code",
            "user",
            "username",
            "is_active",
        ]

    def validate_user(self, value: Any) -> Any:
        if value is None:
            return value
        taken = Driver.objects.filter(user=value)
        if self.instance is not None:
            taken = taken.exclude(pk=self.instance.pk)
        if taken.exists():
            raise serializers.ValidationError("This login already belongs to another driver.")
        return value


class VehicleSerializer(serializers.ModelSerializer[Vehicle]):
    branch = OrganizationScopedPKField(queryset=Branch.objects.all())
    branch_code = serializers.CharField(source="branch.code", read_only=True)
    kind_label = serializers.CharField(source="get_kind_display", read_only=True)

    class Meta:
        model = Vehicle
        fields = [
            "id",
            "plate_number",
            "kind",
            "kind_label",
            "capacity_kg",
            "branch",
            "branch_code",
            "is_active",
        ]

    def validate_capacity_kg(self, value: Decimal) -> Decimal:
        if value <= 0:
            raise serializers.ValidationError("Must be more than zero.")
        return value

    def validate_plate_number(self, value: str) -> str:
        value = value.strip().upper()
        clash = Vehicle.objects.filter(
            organization_id=current_org_id(self.context["request"]), plate_number__iexact=value
        )
        if self.instance is not None:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            raise serializers.ValidationError("Another vehicle has this plate number.")
        return value


class _BranchCrud(
    _AuditedCrud,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet[Any],
):
    permission_classes = [IsAuthenticated, ActionPermission]
    action_permissions = {
        "list": "deliveries.view",
        "retrieve": "deliveries.view",
        "create": "deliveries.manage",
        "update": "deliveries.manage",
        "partial_update": "deliveries.manage",
    }
    http_method_names = ["get", "post", "patch", "head", "options"]
    model: Any = None

    def get_queryset(self) -> QuerySet[Any]:
        user = self.request.user
        qs = self.model.objects.filter(
            organization_id=current_org_id(self.request),
            branch_id__in=scoped_branches(user, "deliveries.view")
            .values("id")
            .union(scoped_branches(user, "deliveries.manage").values("id")),
        ).select_related("branch")
        branch = uuid_param(self.request, "branch")
        if branch:
            qs = qs.filter(branch_id=branch)
        if self.request.query_params.get("active") == "true":
            qs = qs.filter(is_active=True)
        return qs

    def perform_create(self, serializer: Any) -> None:
        branch = serializer.validated_data["branch"]
        require_scope(self.request.user, "deliveries.manage", branch=branch)
        obj = serializer.save(organization_id=current_org_id(self.request))
        self._audit("created", obj, branch.pk)

    def perform_update(self, serializer: Any) -> None:
        require_scope(self.request.user, "deliveries.manage", branch=serializer.instance.branch)
        branch = serializer.validated_data.get("branch")
        if branch is not None:
            require_scope(self.request.user, "deliveries.manage", branch=branch)
        obj = serializer.save()
        self._audit("updated", obj, obj.branch_id)


@extend_schema(
    parameters=[OpenApiParameter("branch", OpenApiTypes.UUID), OpenApiParameter("active", str)]
)
class DriverViewSet(_BranchCrud):
    serializer_class = DriverSerializer
    queryset = Driver.objects.none()
    model = Driver
    entity_name = "driver"

    def get_queryset(self) -> QuerySet[Any]:
        return super().get_queryset().select_related("user")


@extend_schema(
    parameters=[OpenApiParameter("branch", OpenApiTypes.UUID), OpenApiParameter("active", str)]
)
class VehicleViewSet(_BranchCrud):
    serializer_class = VehicleSerializer
    queryset = Vehicle.objects.none()
    model = Vehicle
    entity_name = "vehicle"


# --- Pick lists ----------------------------------------------------------------------


class PickListLineSerializer(serializers.ModelSerializer[PickListLine]):
    line_no = serializers.IntegerField(source="order_line.line_no")
    sku = serializers.CharField(source="order_line.variant.sku")
    name = serializers.CharField(source="order_line.variant.product.name")
    base_unit = serializers.CharField(source="order_line.variant.product.base_unit.code")
    location_code = serializers.CharField(source="location.code")
    lot_number = serializers.CharField(source="lot.lot_number", allow_null=True)

    class Meta:
        model = PickListLine
        fields = [
            "id",
            "line_no",
            "sku",
            "name",
            "base_unit",
            "location_code",
            "lot_number",
            "quantity",
            "picked_quantity",
        ]
        read_only_fields = fields


class PickListSerializer(serializers.ModelSerializer[PickList]):
    status_label = serializers.CharField(source="get_status_display")
    order = serializers.UUIDField(source="order.pk")
    order_number = serializers.CharField(source="order.number")
    contact_name = serializers.CharField(source="order.contact_name")
    warehouse_code = serializers.CharField(source="warehouse.code")
    created_by = serializers.SerializerMethodField()
    picked_by = serializers.SerializerMethodField()
    lines = PickListLineSerializer(many=True)

    class Meta:
        model = PickList
        fields = [
            "id",
            "number",
            "status",
            "status_label",
            "order",
            "order_number",
            "contact_name",
            "warehouse",
            "warehouse_code",
            "note",
            "created_by",
            "created_at",
            "picked_by",
            "picked_at",
            "lines",
        ]
        read_only_fields = fields

    def get_created_by(self, obj: PickList) -> str | None:
        return _name(obj.created_by)

    def get_picked_by(self, obj: PickList) -> str | None:
        return _name(obj.picked_by)


class PickListCreateSerializer(serializers.Serializer[Any]):
    order = serializers.UUIDField()


class PickConfirmSerializer(serializers.Serializer[Any]):
    picked = serializers.DictField(
        child=serializers.DecimalField(max_digits=18, decimal_places=4), required=False
    )
    note = serializers.CharField(max_length=300, required=False, allow_blank=True)


class PickCancelSerializer(serializers.Serializer[Any]):
    reason = serializers.CharField(max_length=200, required=False, allow_blank=True)


def _order_for(request: Request, order_id: Any) -> OnlineOrder:
    order = (
        OnlineOrder.objects.filter(organization_id=current_org_id(request), pk=order_id)
        .select_related("warehouse", "branch")
        .first()
    )
    if order is None:
        raise NotFound("Order not found.")
    return order


@extend_schema(
    parameters=[
        OpenApiParameter("status", str),
        OpenApiParameter("warehouse", OpenApiTypes.UUID),
        OpenApiParameter("order", OpenApiTypes.UUID),
    ]
)
class PickListViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet[PickList]
):
    permission_classes = [IsAuthenticated, ActionPermission]
    action_permissions = {
        "list": "deliveries.view",
        "retrieve": "deliveries.view",
        "create": "deliveries.pick",
        "confirm": "deliveries.pick",
        "cancel": "deliveries.pick",
    }
    serializer_class = PickListSerializer
    queryset = PickList.objects.none()

    def get_queryset(self) -> QuerySet[PickList]:
        user = self.request.user
        qs = (
            PickList.objects.filter(organization_id=current_org_id(self.request))
            .filter(visible_to(user, "deliveries.view", "deliveries.pick"))
            .select_related("order__branch", "warehouse", "created_by", "picked_by")
            .prefetch_related(
                Prefetch(
                    "lines",
                    PickListLine.objects.select_related(
                        "order_line__variant__product__base_unit", "location", "lot"
                    ),
                )
            )
        )
        params = self.request.query_params
        if params.get("status"):
            qs = qs.filter(status__in=params["status"].split(","))
        for name in ("warehouse", "order"):
            value = uuid_param(self.request, name)
            if value:
                qs = qs.filter(**{f"{name}_id": value})
        return qs.order_by("-created_at")

    def _fresh(self, pick_list: PickList) -> Response:
        return Response(PickListSerializer(self.get_queryset().get(pk=pick_list.pk)).data)

    @extend_schema(request=PickListCreateSerializer, responses={201: PickListSerializer})
    def create(self, request: Request) -> Response:
        data = PickListCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        order = _order_for(request, data.validated_data["order"])
        require_allowed(
            request.user, "deliveries.pick", warehouse=order.warehouse, branch=order.branch
        )
        pick_list = services.create_pick_list(order, user=request.user, request=request)
        response = self._fresh(pick_list)
        response.status_code = 201
        return response

    @extend_schema(request=PickConfirmSerializer, responses={200: PickListSerializer})
    @action(detail=True, methods=["post"])
    def confirm(self, request: Request, pk: str | None = None) -> Response:
        pick_list = self.get_object()
        require_allowed(
            request.user,
            "deliveries.pick",
            warehouse=pick_list.warehouse,
            branch=pick_list.order.branch,
        )
        data = PickConfirmSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        services.confirm_pick(
            pick_list,
            picked=data.validated_data.get("picked"),
            note=data.validated_data.get("note", ""),
            user=request.user,
            request=request,
        )
        return self._fresh(pick_list)

    @extend_schema(request=PickCancelSerializer, responses={200: PickListSerializer})
    @action(detail=True, methods=["post"])
    def cancel(self, request: Request, pk: str | None = None) -> Response:
        pick_list = self.get_object()
        require_allowed(
            request.user,
            "deliveries.pick",
            warehouse=pick_list.warehouse,
            branch=pick_list.order.branch,
        )
        data = PickCancelSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        services.cancel_pick_list(
            pick_list,
            user=request.user,
            reason=data.validated_data.get("reason", ""),
            request=request,
        )
        return self._fresh(pick_list)


# --- Deliveries ----------------------------------------------------------------------


class DeliveryPermission(ActionPermission):
    """``ActionPermission``, and a driver may use ``driver_actions`` on deliveries
    assigned to them (checked again on the object)."""

    def has_permission(self, request: Request, view: APIView) -> bool:
        if super().has_permission(request, view):
            return True
        return getattr(view, "action", None) in getattr(
            view, "driver_actions", set()
        ) and has_permission_anywhere(request.user, "deliveries.deliver")


class DeliveryLineSerializer(serializers.ModelSerializer[DeliveryLine]):
    order_line = serializers.UUIDField(source="order_line.pk")
    line_no = serializers.IntegerField(source="order_line.line_no")
    sku = serializers.CharField(source="order_line.variant.sku")
    name = serializers.CharField(source="order_line.variant.product.name")
    name_ar = serializers.CharField(source="order_line.variant.product.name_ar")
    base_unit = serializers.CharField(source="order_line.variant.product.base_unit.code")

    class Meta:
        model = DeliveryLine
        fields = [
            "id",
            "order_line",
            "line_no",
            "sku",
            "name",
            "name_ar",
            "base_unit",
            "quantity",
            "delivered_quantity",
        ]
        read_only_fields = fields


class DeliveryListSerializer(serializers.ModelSerializer[Delivery]):
    status_label = serializers.CharField(source="get_status_display")
    slot_label = serializers.CharField(source="get_slot_display")
    order = serializers.UUIDField(source="order.pk")
    order_number = serializers.CharField(source="order.number")
    contact_name = serializers.CharField(source="order.contact_name")
    contact_phone = serializers.CharField(source="order.contact_phone")
    area = serializers.SerializerMethodField()
    warehouse_code = serializers.CharField(source="warehouse.code")
    zone_code = serializers.CharField(source="zone.code", allow_null=True)
    driver_name = serializers.CharField(source="driver.name", allow_null=True)
    vehicle_plate = serializers.CharField(source="vehicle.plate_number", allow_null=True)

    class Meta:
        model = Delivery
        fields = [
            "id",
            "number",
            "status",
            "status_label",
            "order",
            "order_number",
            "contact_name",
            "contact_phone",
            "area",
            "warehouse",
            "warehouse_code",
            "zone",
            "zone_code",
            "scheduled_date",
            "slot",
            "slot_label",
            "driver",
            "driver_name",
            "vehicle",
            "vehicle_plate",
            "weight_kg",
            "attempts",
            "dispatched_at",
            "delivered_at",
            "failure_reason",
            "created_at",
        ]
        read_only_fields = fields

    def get_area(self, obj: Delivery) -> str:
        return str((obj.order.delivery_address or {}).get("area", ""))


class DeliverySerializer(DeliveryListSerializer):
    failure_reason_label = serializers.CharField(source="get_failure_reason_display")
    delivery_address = serializers.JSONField(source="order.delivery_address")
    order_note = serializers.CharField(source="order.note")
    driver_phone = serializers.CharField(source="driver.phone", allow_null=True)
    lines = DeliveryLineSerializer(many=True)
    events = serializers.SerializerMethodField()
    proof = serializers.SerializerMethodField()
    created_by = serializers.SerializerMethodField()

    class Meta(DeliveryListSerializer.Meta):
        fields = [
            *DeliveryListSerializer.Meta.fields,
            "failure_reason_label",
            "failure_note",
            "cancel_reason",
            "delivery_address",
            "order_note",
            "driver_phone",
            "lines",
            "events",
            "proof",
            "created_by",
        ]
        read_only_fields = fields

    def get_created_by(self, obj: Delivery) -> str | None:
        return _name(obj.created_by)

    @extend_schema_field(OpenApiTypes.OBJECT)
    def get_events(self, obj: Delivery) -> list[dict[str, Any]]:
        return [
            {
                "status": e.status,
                "status_label": e.get_status_display(),
                "note": e.note,
                "user": _name(e.user),
                "at": e.at.isoformat(),
            }
            for e in obj.events.all()
        ]

    @extend_schema_field(OpenApiTypes.OBJECT)
    def get_proof(self, obj: Delivery) -> dict[str, Any] | None:
        proof = getattr(obj, "proof", None)
        if proof is None:
            return None
        base = f"/api/v1/deliveries/{obj.pk}/proof/"
        return {
            "recipient_name": proof.recipient_name,
            "note": proof.note,
            "latitude": str(proof.latitude) if proof.latitude is not None else None,
            "longitude": str(proof.longitude) if proof.longitude is not None else None,
            "recorded_by": _name(proof.recorded_by),
            "recorded_at": proof.created_at.isoformat(),
            "signature_url": f"{base}signature/" if proof.signature else None,
            "photo_url": f"{base}photo/" if proof.photo else None,
        }


class PlanDeliverySerializer(serializers.Serializer[Any]):
    order = serializers.UUIDField()
    quantities = serializers.DictField(
        child=serializers.DecimalField(max_digits=18, decimal_places=4), required=False
    )


class ScheduleSerializer(serializers.Serializer[Any]):
    scheduled_date = serializers.DateField()
    slot = serializers.ChoiceField(choices=DeliverySlot.choices)
    driver = OrganizationScopedPKField(queryset=Driver.objects.all())
    vehicle = OrganizationScopedPKField(queryset=Vehicle.objects.all())


class FailSerializer(serializers.Serializer[Any]):
    reason = serializers.ChoiceField(choices=FailureReason.choices)
    note = serializers.CharField(max_length=300, required=False, allow_blank=True)


class DeliveryCancelSerializer(serializers.Serializer[Any]):
    reason = serializers.CharField(max_length=200)


class CompleteSerializer(serializers.Serializer[Any]):
    recipient_name = serializers.CharField(max_length=100)
    signature = serializers.FileField(required=False, allow_null=True)
    photo = serializers.FileField(required=False, allow_null=True)
    note = serializers.CharField(max_length=300, required=False, allow_blank=True)
    latitude = serializers.DecimalField(
        max_digits=9, decimal_places=6, required=False, allow_null=True,
        min_value=Decimal(-90), max_value=Decimal(90),
    )  # fmt: skip
    longitude = serializers.DecimalField(
        max_digits=9, decimal_places=6, required=False, allow_null=True,
        min_value=Decimal(-180), max_value=Decimal(180),
    )  # fmt: skip
    delivered = serializers.JSONField(
        required=False, help_text="Accepted quantity per delivery line id; default all"
    )


def _deliveries_qs() -> QuerySet[Delivery]:
    return Delivery.objects.select_related(
        "order__branch",
        "warehouse",
        "zone",
        "driver",
        "vehicle",
        "created_by",
        "proof__recorded_by",
    ).prefetch_related(
        Prefetch(
            "lines",
            DeliveryLine.objects.select_related("order_line__variant__product__base_unit"),
        ),
        "events__user",
    )


def _is_assigned_driver(user: Any, delivery: Delivery) -> bool:
    return (
        delivery.driver is not None
        and delivery.driver.user_id is not None
        and delivery.driver.user_id == user.pk
        and delivery.driver.is_active
        and has_permission_anywhere(user, "deliveries.deliver")
    )


@extend_schema(
    parameters=[
        OpenApiParameter("status", str),
        OpenApiParameter("date", OpenApiTypes.DATE),
        OpenApiParameter("warehouse", OpenApiTypes.UUID),
        OpenApiParameter("driver", OpenApiTypes.UUID),
        OpenApiParameter("order", OpenApiTypes.UUID),
        OpenApiParameter("search", str, description="Delivery or order number, or name"),
    ]
)
class DeliveryViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet[Delivery]
):
    permission_classes = [IsAuthenticated, DeliveryPermission]
    action_permissions = {
        "list": "deliveries.view",
        "retrieve": "deliveries.view",
        "create": "deliveries.dispatch",
        "schedule": "deliveries.dispatch",
        "send_out": "deliveries.dispatch",
        "cancel": "deliveries.dispatch",
        "complete": "deliveries.deliver",
        "fail": "deliveries.deliver",
        "proof": "deliveries.view",
        "crew": "deliveries.dispatch",
        "mine": "deliveries.deliver",
    }
    driver_actions = {"retrieve", "send_out", "complete", "fail", "proof"}
    serializer_class = DeliverySerializer
    queryset = Delivery.objects.none()
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def get_serializer_class(self) -> Any:
        return DeliveryListSerializer if self.action in ("list", "mine") else DeliverySerializer

    def get_queryset(self) -> QuerySet[Delivery]:
        user = self.request.user
        qs = _deliveries_qs().filter(organization_id=current_org_id(self.request))
        if self.action == "mine":
            qs = qs.filter(driver__user_id=user.pk)  # type: ignore[misc]
        else:
            visible = visible_to(user, "deliveries.view")
            if self.action in self.driver_actions:
                visible |= Q(driver__user_id=user.pk)
            qs = qs.filter(visible)
        if self.action not in ("list", "mine"):
            return qs
        params = self.request.query_params
        if params.get("status"):
            qs = qs.filter(status__in=params["status"].split(","))
        if params.get("date"):
            try:
                qs = qs.filter(scheduled_date=datetime.date.fromisoformat(params["date"]))
            except ValueError as exc:
                raise serializers.ValidationError({"date": "Use YYYY-MM-DD."}) from exc
        for name in ("warehouse", "driver", "order"):
            value = uuid_param(self.request, name)
            if value:
                qs = qs.filter(**{f"{name}_id": value})
        search = (params.get("search") or "").strip()
        if search:
            qs = qs.filter(
                Q(number__icontains=search)
                | Q(order__number__icontains=search)
                | Q(order__contact_name__icontains=search)
            )
        if self.action == "mine":
            return qs.order_by("scheduled_date", "slot", "created_at")
        return qs.order_by("-created_at")

    def _delivery(self, code: str) -> Delivery:
        """The delivery, if the caller holds ``code`` in its warehouse or is its
        assigned driver (for driver actions)."""
        delivery = self.get_object()
        user = self.request.user
        if allowed(user, code, warehouse=delivery.warehouse, branch=delivery.order.branch):
            return delivery
        if self.action in self.driver_actions and _is_assigned_driver(user, delivery):
            return delivery
        raise PermissionDenied("You do not have permission for this delivery.")

    def retrieve(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        return Response(DeliverySerializer(self._delivery("deliveries.view")).data)

    def _fresh(self, delivery: Delivery) -> Response:
        return Response(DeliverySerializer(_deliveries_qs().get(pk=delivery.pk)).data)

    @extend_schema(request=PlanDeliverySerializer, responses={201: DeliverySerializer})
    def create(self, request: Request) -> Response:
        data = PlanDeliverySerializer(data=request.data)
        data.is_valid(raise_exception=True)
        order = _order_for(request, data.validated_data["order"])
        require_allowed(
            request.user, "deliveries.dispatch", warehouse=order.warehouse, branch=order.branch
        )
        quantities = data.validated_data.get("quantities")
        delivery = services.plan_delivery(
            order,
            quantities={str(k): v for k, v in quantities.items()} if quantities else None,
            user=request.user,
            request=request,
        )
        response = self._fresh(delivery)
        response.status_code = 201
        return response

    @extend_schema(request=ScheduleSerializer, responses={200: DeliverySerializer})
    @action(detail=True, methods=["post"])
    def schedule(self, request: Request, pk: str | None = None) -> Response:
        """Assign the driver, vehicle, date and slot; also reschedules a failed one."""
        delivery = self._delivery("deliveries.dispatch")
        data = ScheduleSerializer(data=request.data, context={"request": request})
        data.is_valid(raise_exception=True)
        services.schedule(
            delivery,
            services.Assignment(**data.validated_data),
            user=request.user,
            request=request,
        )
        return self._fresh(delivery)

    @extend_schema(request=None, responses={200: DeliverySerializer})
    @action(detail=True, methods=["post"], url_path="dispatch")
    def send_out(self, request: Request, pk: str | None = None) -> Response:
        """The delivery leaves the warehouse (the driver or the dispatcher)."""
        delivery = self._delivery("deliveries.dispatch")
        services.dispatch(delivery, user=request.user, request=request)
        return self._fresh(delivery)

    @extend_schema(
        request={"multipart/form-data": CompleteSerializer, "application/json": CompleteSerializer},
        responses={200: DeliverySerializer},
    )
    @action(detail=True, methods=["post"])
    def complete(self, request: Request, pk: str | None = None) -> Response:
        """Proof of delivery: who received it, a signature or photo (PNG or JPEG,
        up to 5 MB each), optionally the location and accepted quantities."""
        delivery = self._delivery("deliveries.deliver")
        data = CompleteSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        services.complete(
            delivery,
            services.Proof(
                recipient_name=v["recipient_name"],
                signature=v.get("signature"),
                photo=v.get("photo"),
                note=v.get("note", ""),
                latitude=v.get("latitude"),
                longitude=v.get("longitude"),
            ),
            delivered=_quantity_map(v.get("delivered"), "delivered"),
            user=request.user,
            request=request,
        )
        return self._fresh(delivery)

    @extend_schema(request=FailSerializer, responses={200: DeliverySerializer})
    @action(detail=True, methods=["post"])
    def fail(self, request: Request, pk: str | None = None) -> Response:
        delivery = self._delivery("deliveries.deliver")
        data = FailSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        services.fail(
            delivery,
            reason=data.validated_data["reason"],
            note=data.validated_data.get("note", ""),
            user=request.user,
            request=request,
        )
        return self._fresh(delivery)

    @extend_schema(request=DeliveryCancelSerializer, responses={200: DeliverySerializer})
    @action(detail=True, methods=["post"])
    def cancel(self, request: Request, pk: str | None = None) -> Response:
        delivery = self._delivery("deliveries.dispatch")
        data = DeliveryCancelSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        services.cancel(
            delivery, reason=data.validated_data["reason"], user=request.user, request=request
        )
        return self._fresh(delivery)

    @extend_schema(responses={(200, "image/*"): OpenApiTypes.BINARY})
    @action(detail=True, methods=["get"], url_path=r"proof/(?P<kind>signature|photo)")
    def proof(self, request: Request, pk: str | None = None, kind: str = "") -> FileResponse:
        """Stream a proof-of-delivery image. Never cached, never public."""
        delivery = self._delivery("deliveries.view")
        record = getattr(delivery, "proof", None)
        file = getattr(record, kind, None) if record else None
        if not file:
            raise NotFound("No such file.")
        content_type = "image/png" if file.name.endswith(".png") else "image/jpeg"
        response = FileResponse(file.open("rb"), content_type=content_type)
        response["Cache-Control"] = "private, no-store"
        response["X-Content-Type-Options"] = "nosniff"
        response["Content-Disposition"] = f'inline; filename="{delivery.number}-{kind}"'
        return response

    @extend_schema(
        parameters=[
            OpenApiParameter("date", OpenApiTypes.DATE),
            OpenApiParameter("slot", str, enum=DeliverySlot.values),
        ],
        responses={200: OpenApiTypes.OBJECT},
    )
    @action(detail=True, methods=["get"])
    def crew(self, request: Request, pk: str | None = None) -> Response:
        """Active drivers and vehicles of the order's branch, with each vehicle's load
        already booked for the date and slot."""
        delivery = self._delivery("deliveries.dispatch")
        branch_id = delivery.order.branch_id
        day = _date_param(request, "date", delivery.scheduled_date or timezone.localdate())
        slot = request.query_params.get("slot") or delivery.slot or DeliverySlot.MORNING
        booked = {
            row["vehicle"]: row["kg"]
            for row in Delivery.objects.filter(
                scheduled_date=day,
                slot=slot,
                status__in=[DeliveryStatus.SCHEDULED, DeliveryStatus.OUT_FOR_DELIVERY],
            )
            .exclude(pk=delivery.pk)
            .values("vehicle")
            .annotate(kg=Sum("weight_kg"))
        }
        drivers = Driver.objects.filter(branch_id=branch_id, is_active=True)
        vehicles = Vehicle.objects.filter(branch_id=branch_id, is_active=True)
        return Response(
            {
                "date": day.isoformat(),
                "slot": slot,
                "drivers": [{"id": str(d.pk), "name": d.name, "phone": d.phone} for d in drivers],
                "vehicles": [
                    {
                        "id": str(v.pk),
                        "plate_number": v.plate_number,
                        "kind_label": v.get_kind_display(),
                        "capacity_kg": str(v.capacity_kg),
                        "booked_kg": str(booked.get(v.pk) or Decimal(0)),
                    }
                    for v in vehicles
                ],
            }
        )

    @extend_schema(responses={200: DeliveryListSerializer(many=True)})
    @action(detail=False, methods=["get"])
    def mine(self, request: Request) -> Response:
        """The signed-in driver's open deliveries, and the ones finished today."""
        today = timezone.localdate()
        qs = self.get_queryset().filter(
            Q(status__in=[DeliveryStatus.SCHEDULED, DeliveryStatus.OUT_FOR_DELIVERY])
            | Q(delivered_at__date=today)
            | Q(status=DeliveryStatus.FAILED, updated_at__date=today)
        )
        return Response(DeliveryListSerializer(qs[:200], many=True).data)


# --- Dashboard and report ------------------------------------------------------------


def _date_param(request: Request, name: str, default: datetime.date) -> datetime.date:
    raw = request.query_params.get(name)
    if not raw:
        return default
    try:
        return datetime.date.fromisoformat(raw)
    except ValueError as exc:
        raise serializers.ValidationError({name: "Use YYYY-MM-DD."}) from exc


class DeliveryDashboardView(APIView):
    """What the delivery team needs today: orders to pick and to plan, the day's
    deliveries by status and driver, and failed deliveries to reschedule."""

    permission_classes = [IsAuthenticated, ActionPermission]
    action_permissions = {"get": "deliveries.view"}

    @extend_schema(
        parameters=[OpenApiParameter("date", OpenApiTypes.DATE)],
        responses={200: OpenApiTypes.OBJECT},
    )
    def get(self, request: Request) -> Response:
        day = _date_param(request, "date", timezone.localdate())
        org = current_org_id(request)
        visible = visible_to(request.user, "deliveries.view")
        orders = OnlineOrder.objects.filter(
            visible_to(request.user, "deliveries.view", branch="branch"),
            organization_id=org,
            fulfilment_method=FulfilmentMethod.DELIVERY,
            status=OrderStatus.CONFIRMED,
            payment_status=OrderPaymentStatus.PAID,
        ).prefetch_related("lines", "deliveries__lines", "pick_lists")
        to_pick, to_plan = [], []
        for order in orders.order_by("confirmed_at"):
            lines = list(order.lines.all())
            summary = {
                "id": str(order.pk),
                "number": order.number,
                "contact_name": order.contact_name,
                "area": str((order.delivery_address or {}).get("area", "")),
                "confirmed_at": order.confirmed_at.isoformat() if order.confirmed_at else None,
                "fulfilment_status": order.fulfilment_status,
            }
            if any(ln.picked_quantity < ln.base_quantity for ln in lines):
                summary["open_pick_list"] = next(
                    (p.number for p in order.pick_lists.all() if p.status == PickListStatus.OPEN),
                    None,
                )
                to_pick.append(summary)
            planned: dict[Any, Decimal] = {}
            for d in order.deliveries.all():
                if d.status in OPEN_DELIVERY_STATUSES:
                    for dl in d.lines.all():
                        planned[dl.order_line_id] = planned.get(dl.order_line_id, Decimal(0)) + (
                            dl.quantity
                        )
            if any(
                ln.picked_quantity - ln.delivered_quantity - planned.get(ln.pk, Decimal(0)) > 0
                for ln in lines
            ):
                to_plan.append(summary)
        deliveries = Delivery.objects.filter(visible, organization_id=org)
        today = deliveries.filter(scheduled_date=day)
        by_status = dict.fromkeys(DeliveryStatus.values, 0)
        for row in today.values("status").annotate(n=Count("id")):
            by_status[row["status"]] = row["n"]
        by_driver = [
            {
                "driver": row["driver__name"],
                "vehicle": row["vehicle__plate_number"],
                "total": row["total"],
                "delivered": row["delivered"],
                "failed": row["failed"],
                "out": row["out"],
                "weight_kg": str(row["weight"] or 0),
            }
            for row in today.exclude(driver=None)
            .values("driver__name", "vehicle__plate_number")
            .annotate(
                total=Count("id"),
                delivered=Count("id", filter=Q(status=DeliveryStatus.DELIVERED)),
                failed=Count("id", filter=Q(status=DeliveryStatus.FAILED)),
                out=Count("id", filter=Q(status=DeliveryStatus.OUT_FOR_DELIVERY)),
                weight=Sum("weight_kg"),
            )
            .order_by("driver__name")
        ]
        to_reschedule = DeliveryListSerializer(
            _deliveries_qs()
            .filter(visible, organization_id=org, status=DeliveryStatus.FAILED)
            .order_by("updated_at")[:50],
            many=True,
        ).data
        unscheduled = DeliveryListSerializer(
            _deliveries_qs()
            .filter(visible, organization_id=org, status=DeliveryStatus.PLANNED)
            .order_by("created_at")[:50],
            many=True,
        ).data
        return Response(
            {
                "date": day.isoformat(),
                "by_status": by_status,
                "by_driver": by_driver,
                "orders_to_pick": to_pick[:50],
                "orders_to_plan": to_plan[:50],
                "unscheduled": unscheduled,
                "to_reschedule": to_reschedule,
                "partly_delivered_orders": orders.filter(
                    fulfilment_status=FulfilmentStatus.PARTIALLY_FULFILLED
                ).count(),
            }
        )


class DeliveryReportView(APIView):
    """Deliveries scheduled in a period, by driver and by zone."""

    permission_classes = [IsAuthenticated, ActionPermission]
    action_permissions = {"get": "deliveries.view"}

    @extend_schema(
        parameters=[
            OpenApiParameter("from", OpenApiTypes.DATE),
            OpenApiParameter("to", OpenApiTypes.DATE),
        ],
        responses={200: OpenApiTypes.OBJECT},
    )
    def get(self, request: Request) -> Response:
        today = timezone.localdate()
        start = _date_param(request, "from", today - datetime.timedelta(days=30))
        end = _date_param(request, "to", today)
        if end < start:
            raise serializers.ValidationError({"to": "Must not be before the start."})
        if (end - start).days > 366:
            raise serializers.ValidationError({"to": "Choose at most a year."})
        qs = Delivery.objects.filter(
            visible_to(request.user, "deliveries.view"),
            organization_id=current_org_id(request),
            scheduled_date__range=(start, end),
        ).exclude(status=DeliveryStatus.CANCELLED)

        def rows(key: str, label: str) -> list[dict[str, Any]]:
            # Counted apart: joining events would multiply the delivery counts.
            failures = {
                r[f"delivery__{key}"]: r["n"]
                for r in DeliveryEvent.objects.filter(delivery__in=qs, status=DeliveryStatus.FAILED)
                .values(f"delivery__{key}")
                .annotate(n=Count("id"))
            }
            result = []
            for row in (
                qs.values(key, label)
                .annotate(
                    total=Count("id"),
                    delivered=Count("id", filter=Q(status=DeliveryStatus.DELIVERED)),
                    first_attempt=Count(
                        "id", filter=Q(status=DeliveryStatus.DELIVERED, attempts=1)
                    ),
                    open=Count("id", filter=Q(status__in=OPEN_DELIVERY_STATUSES)),
                    weight=Sum("weight_kg", filter=Q(status=DeliveryStatus.DELIVERED)),
                )
                .order_by(label)
            ):
                delivered = row["delivered"]
                failed = failures.get(row[key], 0)
                result.append(
                    {
                        "id": str(row[key]) if row[key] else None,
                        "name": row[label] or "Unassigned",
                        "total": row["total"],
                        "delivered": delivered,
                        "open": row["open"],
                        "failed_attempts": failed,
                        "first_attempt_rate": (
                            f"{Decimal(row['first_attempt'] * 100) / delivered:.1f}"
                            if delivered
                            else None
                        ),
                        "delivered_weight_kg": str(row["weight"] or 0),
                    }
                )
            return result

        return Response(
            {
                "from": start.isoformat(),
                "to": end.isoformat(),
                "by_driver": rows("driver", "driver__name"),
                "by_zone": rows("zone", "zone__name"),
            }
        )
