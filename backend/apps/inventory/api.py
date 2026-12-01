"""Inventory API: stock levels, the movement ledger, valuation, reservations,
reorder rules, transfers, adjustments and stocktakes.

Reads are limited to warehouses where the caller holds ``inventory.view``.
Every write checks the permission for the warehouse it touches.
"""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
from typing import Any

from django.db.models import F, Q, QuerySet, Sum
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.permissions import ActionPermission, current_org_id, require_scope
from apps.access.services import has_permission, scoped_warehouses
from apps.audit.services import record_event
from apps.catalog.models import ProductVariant
from apps.core.serializers import OrganizationScopedPKField, uuid_param
from apps.organizations.models import StockLocation, Warehouse

from . import documents, services
from .api_base import (
    CostHidingMixin,
    LineListField,
    WarehouseDocumentViewSet,
    can_view_cost,
    csv_export,
    price_field,
    qty_field,
)
from .models import (
    AdjustmentReason,
    Lot,
    MovementType,
    ReorderRule,
    SerialNumber,
    StockAdjustment,
    StockBalance,
    StockMovement,
    StockReservation,
    Stocktake,
    StocktakeLine,
    StockTransfer,
    VariantCost,
)


def _name(user: Any) -> str | None:
    if user is None:
        return None
    return user.get_full_name() or user.get_username()


def location_field(**kwargs: Any) -> OrganizationScopedPKField:
    return OrganizationScopedPKField(
        queryset=StockLocation.objects.select_related("warehouse"),
        org_lookup="warehouse__organization_id",
        **kwargs,
    )


def variant_field() -> OrganizationScopedPKField:
    return OrganizationScopedPKField(queryset=ProductVariant.objects.select_related("product"))


class ItemFields(serializers.Serializer[Any]):
    """Read-only item description shared by lines and rows with a ``variant``."""

    sku = serializers.CharField(source="variant.sku", read_only=True)
    item_name = serializers.CharField(source="variant.product.name", read_only=True)
    unit = serializers.CharField(source="variant.product.base_unit.code", read_only=True)
    tracking = serializers.CharField(source="variant.product.tracking", read_only=True)


# --- Stock balances, levels and the ledger -----------------------------------------


class StockBalanceSerializer(ItemFields, serializers.ModelSerializer[StockBalance]):
    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True)
    location_code = serializers.CharField(source="location.code", read_only=True)
    lot_number = serializers.CharField(source="lot.lot_number", read_only=True, default=None)
    available = qty_field(read_only=True)

    class Meta:
        model = StockBalance
        fields = [
            "id", "warehouse", "warehouse_code", "location", "location_code", "variant", "sku",
            "item_name", "unit", "tracking", "lot", "lot_number", "on_hand", "reserved",
            "available", "quarantine", "damaged", "updated_at",
        ]  # fmt: skip
        read_only_fields = fields


def _variant_search(
    qs: QuerySet[Any], request: Request, prefix: str = "variant__"
) -> QuerySet[Any]:
    search = (request.query_params.get("search") or "").strip()
    if search:
        qs = qs.filter(
            Q(**{f"{prefix}sku__icontains": search})
            | Q(**{f"{prefix}product__name__icontains": search})
        )
    return qs


@extend_schema(
    parameters=[
        OpenApiParameter("warehouse", OpenApiTypes.UUID),
        OpenApiParameter("location", OpenApiTypes.UUID),
        OpenApiParameter("variant", OpenApiTypes.UUID),
        OpenApiParameter("search", str),
    ]
)
class StockBalanceViewSet(mixins.ListModelMixin, viewsets.GenericViewSet[StockBalance]):
    """Stock per location, item and lot. Rows with nothing in any bucket are hidden."""

    serializer_class = StockBalanceSerializer
    queryset = StockBalance.objects.none()
    permission_classes = [IsAuthenticated, ActionPermission]
    action_permissions = {"list": "inventory.view"}

    def get_queryset(self) -> QuerySet[StockBalance]:
        qs = StockBalance.objects.filter(
            warehouse__in=scoped_warehouses(self.request.user, "inventory.view")
        ).filter(services.nonzero_balances())
        for param, lookup in (("warehouse", "warehouse_id"), ("location", "location_id"),
                              ("variant", "variant_id")):  # fmt: skip
            value = uuid_param(self.request, param)
            if value:
                qs = qs.filter(**{lookup: value})
        qs = _variant_search(qs, self.request)
        return qs.select_related(
            "warehouse", "location", "lot", "variant__product__base_unit"
        ).order_by("variant__sku", "warehouse__code", "location__code")


def stock_levels(request: Request) -> list[dict[str, Any]]:
    """One row per warehouse and item: buckets, incoming, in transit and reorder level."""
    from apps.purchasing.models import OrderStatus, PurchaseOrderLine

    warehouses = scoped_warehouses(request.user, "inventory.view")
    warehouse_id = uuid_param(request, "warehouse")
    if warehouse_id:
        warehouses = warehouses.filter(id=warehouse_id)
    wh = {w.pk: w for w in warehouses}
    zero = Decimal(0)
    rows: dict[tuple[Any, Any], dict[str, Any]] = defaultdict(
        lambda: {"on_hand": zero, "reserved": zero, "quarantine": zero, "damaged": zero,
                 "incoming": zero, "in_transit": zero, "min_quantity": None,
                 "reorder_quantity": None}
    )  # fmt: skip
    balances = _variant_search(StockBalance.objects.filter(warehouse_id__in=wh), request)
    for r in balances.values("warehouse_id", "variant_id").annotate(
        on_hand=Sum("on_hand"), reserved=Sum("reserved"), quarantine=Sum("quarantine"),
        damaged=Sum("damaged"),
    ):  # fmt: skip
        row = rows[(r["warehouse_id"], r["variant_id"])]
        for key in ("on_hand", "reserved", "quarantine", "damaged"):
            row[key] = r[key]
    rules = _variant_search(ReorderRule.objects.filter(warehouse_id__in=wh), request)
    for rule in rules:
        row = rows[(rule.warehouse_id, rule.variant_id)]
        row["min_quantity"] = rule.min_quantity
        row["reorder_quantity"] = rule.reorder_quantity
    open_lines = _variant_search(
        PurchaseOrderLine.objects.filter(
            order__warehouse_id__in=wh,
            order__status__in=[OrderStatus.APPROVED, OrderStatus.PARTIALLY_RECEIVED],
        ),
        request,
    )
    for r in open_lines.values("order__warehouse_id", "variant_id").annotate(
        qty=Sum((F("quantity") - F("received_quantity")) * F("factor"))
    ):
        rows[(r["order__warehouse_id"], r["variant_id"])]["incoming"] = r["qty"]
    from .models import StockTransferLine, TransferStatus

    transit = _variant_search(
        StockTransferLine.objects.filter(
            transfer__to_warehouse_id__in=wh,
            transfer__status__in=[TransferStatus.DISPATCHED, TransferStatus.PARTIALLY_RECEIVED],
        ),
        request,
    )
    for r in transit.values("transfer__to_warehouse_id", "variant_id").annotate(
        qty=Sum(F("dispatched_quantity") - F("received_quantity"))
    ):
        rows[(r["transfer__to_warehouse_id"], r["variant_id"])]["in_transit"] = r["qty"]

    variants = {
        v.pk: v
        for v in ProductVariant.objects.filter(id__in={k[1] for k in rows}).select_related(
            "product__base_unit"
        )
    }
    low_only = request.query_params.get("low") == "true"
    result = []
    for (warehouse_pk, variant_pk), row in rows.items():
        variant = variants[variant_pk]
        available = row["on_hand"] - row["reserved"]
        minimum = row["min_quantity"]
        low = minimum is not None and minimum > 0 and available <= minimum
        if low_only and not low:
            continue
        if not low and not any(row[k] for k in ("on_hand", "reserved", "quarantine", "damaged",
                                                "incoming", "in_transit")):  # fmt: skip
            continue
        suggested = zero
        if low:
            gap = minimum - available - row["incoming"] - row["in_transit"]
            suggested = max(gap, row["reorder_quantity"] or zero) if gap > 0 else zero
        warehouse = wh[warehouse_pk]
        result.append({
            "warehouse": str(warehouse_pk), "warehouse_code": warehouse.code,
            "variant": str(variant_pk), "sku": variant.sku, "item_name": variant.product.name,
            "unit": variant.product.base_unit.code,
            "on_hand": row["on_hand"], "reserved": row["reserved"], "available": available,
            "quarantine": row["quarantine"], "damaged": row["damaged"],
            "incoming": row["incoming"], "in_transit": row["in_transit"],
            "min_quantity": minimum, "reorder_quantity": row["reorder_quantity"],
            "low": low, "suggested_order": suggested,
        })  # fmt: skip
    result.sort(key=lambda r: (not r["low"], r["sku"], r["warehouse_code"]))
    return result


class StockLevelSerializer(serializers.Serializer[Any]):
    warehouse = serializers.UUIDField()
    warehouse_code = serializers.CharField()
    variant = serializers.UUIDField()
    sku = serializers.CharField()
    item_name = serializers.CharField()
    unit = serializers.CharField()
    on_hand = qty_field()
    reserved = qty_field()
    available = qty_field()
    quarantine = qty_field()
    damaged = qty_field()
    incoming = qty_field()
    in_transit = qty_field()
    min_quantity = qty_field(allow_null=True)
    reorder_quantity = qty_field(allow_null=True)
    low = serializers.BooleanField()
    suggested_order = qty_field()


LEVEL_PARAMS = [
    OpenApiParameter("warehouse", OpenApiTypes.UUID),
    OpenApiParameter("search", str),
    OpenApiParameter("low", OpenApiTypes.BOOL, description="Only items at or below their minimum"),
]


class StockLevelViewSet(viewsets.GenericViewSet[Any]):
    """Stock by warehouse and item, with incoming and in-transit quantities.
    ``?low=true`` is the low-stock report; ``/stock-levels/export/`` downloads it as CSV."""

    serializer_class = StockLevelSerializer
    permission_classes = [IsAuthenticated, ActionPermission]
    action_permissions = {"list": "inventory.view", "export": "inventory.view"}

    @extend_schema(parameters=LEVEL_PARAMS, responses=StockLevelSerializer(many=True))
    def list(self, request: Request) -> Response:
        rows = stock_levels(request)
        page = self.paginate_queryset(rows)  # type: ignore[arg-type]
        data = StockLevelSerializer(page if page is not None else rows, many=True).data
        return self.get_paginated_response(data) if page is not None else Response(data)

    @extend_schema(parameters=LEVEL_PARAMS, responses={(200, "text/csv"): OpenApiTypes.BINARY})
    @action(detail=False, methods=["get"])
    def export(self, request: Request) -> Any:
        rows = stock_levels(request)
        keys = ["warehouse_code", "sku", "item_name", "unit", "on_hand", "reserved", "available",
                "quarantine", "damaged", "incoming", "in_transit", "min_quantity",
                "reorder_quantity", "low", "suggested_order"]  # fmt: skip
        name = "low-stock" if request.query_params.get("low") == "true" else "stock-levels"
        return csv_export(request, name, keys, ([r[k] for k in keys] for r in rows))


class StockMovementSerializer(CostHidingMixin, ItemFields,
                              serializers.ModelSerializer[StockMovement]):  # fmt: skip
    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True)
    location_code = serializers.CharField(source="location.code", read_only=True)
    lot_number = serializers.CharField(source="lot.lot_number", read_only=True, default=None)
    movement_type_label = serializers.CharField(source="get_movement_type_display", read_only=True)
    posted_by_name = serializers.SerializerMethodField()
    reversed = serializers.SerializerMethodField()

    class Meta:
        model = StockMovement
        fields = [
            "id", "posted_at", "warehouse", "warehouse_code", "location", "location_code",
            "variant", "sku", "item_name", "unit", "tracking", "lot", "lot_number",
            "movement_type", "movement_type_label", "bucket", "quantity", "bucket_balance_after",
            "unit_cost", "value", "document_type", "document_id", "document_number",
            "reversal_of", "reversed", "serials", "note", "posted_by_name", "request_id",
        ]  # fmt: skip
        read_only_fields = fields

    def get_posted_by_name(self, obj: StockMovement) -> str | None:
        return _name(obj.posted_by)

    def get_reversed(self, obj: StockMovement) -> bool:
        return bool(getattr(obj, "reversal_count", 0))


MOVEMENT_PARAMS = [
    OpenApiParameter("warehouse", OpenApiTypes.UUID),
    OpenApiParameter("variant", OpenApiTypes.UUID),
    OpenApiParameter("movement_type", str, enum=MovementType.values),
    OpenApiParameter("document_type", str),
    OpenApiParameter("document_id", str),
    OpenApiParameter("date_from", OpenApiTypes.DATE),
    OpenApiParameter("date_to", OpenApiTypes.DATE),
    OpenApiParameter("search", str),
]


class ReverseSerializer(serializers.Serializer[Any]):
    reason = serializers.CharField(max_length=200)


@extend_schema(parameters=MOVEMENT_PARAMS)
class StockMovementViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet[StockMovement]
):
    """The stock ledger. Movements are never changed; ``reverse`` posts the opposite."""

    serializer_class = StockMovementSerializer
    queryset = StockMovement.objects.none()
    permission_classes = [IsAuthenticated, ActionPermission]
    action_permissions = {
        "list": "inventory.view", "retrieve": "inventory.view", "export": "inventory.view",
        "reverse": "inventory.approve",
    }  # fmt: skip

    def get_queryset(self) -> QuerySet[StockMovement]:
        from django.db.models import Count

        qs = StockMovement.objects.filter(
            warehouse__in=scoped_warehouses(self.request.user, "inventory.view")
        )
        params = self.request.query_params
        for param, lookup in (("warehouse", "warehouse_id"), ("variant", "variant_id")):
            value = uuid_param(self.request, param)
            if value:
                qs = qs.filter(**{lookup: value})
        for param in ("movement_type", "document_type", "document_id"):
            if params.get(param):
                qs = qs.filter(**{param: params[param]})
        date_from = serializers.DateField(required=False).run_validation(params.get("date_from")) \
            if params.get("date_from") else None  # fmt: skip
        date_to = serializers.DateField(required=False).run_validation(params.get("date_to")) \
            if params.get("date_to") else None  # fmt: skip
        if date_from:
            qs = qs.filter(posted_at__date__gte=date_from)
        if date_to:
            qs = qs.filter(posted_at__date__lte=date_to)
        search = (params.get("search") or "").strip()
        if search:
            qs = qs.filter(
                Q(variant__sku__icontains=search)
                | Q(variant__product__name__icontains=search)
                | Q(document_number__icontains=search)
            )
        return (
            qs.select_related(
                "warehouse", "location", "lot", "posted_by", "variant__product__base_unit"
            )  # fmt: skip
            .annotate(reversal_count=Count("reversals"))
            .order_by("-id")
        )

    @extend_schema(parameters=MOVEMENT_PARAMS, responses={(200, "text/csv"): OpenApiTypes.BINARY})
    @action(detail=False, methods=["get"])
    def export(self, request: Request) -> Any:
        qs = self.get_queryset()[:50000]
        cost = can_view_cost(request)
        header = [
            "id",
            "posted_at",
            "warehouse",
            "location",
            "sku",
            "item",
            "unit",
            "lot",
            "type",
            "bucket",
            "quantity",
            "balance_after",
            "document",
            "note",
            "posted_by",
        ]
        if cost:
            header += ["unit_cost", "value"]

        def rows() -> Any:
            for m in qs:
                row = [
                    m.pk,
                    m.posted_at.isoformat(),
                    m.warehouse.code,
                    m.location.code,
                    m.variant.sku,
                    m.variant.product.name,
                    m.variant.product.base_unit.code,
                    m.lot.lot_number if m.lot else "",
                    m.movement_type,
                    m.bucket,
                    m.quantity,
                    m.bucket_balance_after,
                    m.document_number,
                    m.note,
                    _name(m.posted_by),
                ]
                if cost:
                    row += [m.unit_cost, m.value]
                yield row

        return csv_export(request, "stock-movements", header, rows())  # fmt: skip

    @extend_schema(request=ReverseSerializer, responses=StockMovementSerializer)
    @action(detail=True, methods=["post"])
    def reverse(self, request: Request, pk: Any = None) -> Response:
        movement = self.get_object()
        require_scope(request.user, "inventory.approve", warehouse=movement.warehouse)
        body = ReverseSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        reversal = services.reverse_movement(
            movement, user=request.user, reason=body.validated_data["reason"]
        )
        record_event(
            "stock_movement.reversed", actor=request.user, entity=movement,
            branch_id=movement.warehouse.branch_id, request=request,
            metadata={"reversal": reversal.pk, "reason": body.validated_data["reason"]},
        )  # fmt: skip
        return Response(self.get_serializer(self.get_queryset().get(pk=reversal.pk)).data)


class ValuationView(APIView):
    """Stock value by item at weighted average cost, across the organization."""

    permission_classes = [IsAuthenticated, ActionPermission]
    action_permissions = {"get": "products.view_cost"}
    organization_wide_actions = {"get"}

    @extend_schema(
        parameters=[OpenApiParameter("search", str),
                    OpenApiParameter("export", str, enum=["csv"])],
        responses=OpenApiTypes.OBJECT,
    )  # fmt: skip
    def get(self, request: Request) -> Any:
        if not has_permission(request.user, "inventory.view"):
            raise PermissionDenied("Valuation needs organization-wide stock access.")
        qs = _variant_search(
            VariantCost.objects.filter(organization_id=current_org_id(request))
            .exclude(quantity=0, value=0)
            .select_related("variant__product__base_unit"),
            request,
        ).order_by("variant__sku")
        rows = [{
            "variant": str(c.variant_id), "sku": c.variant.sku,
            "item_name": c.variant.product.name, "unit": c.variant.product.base_unit.code,
            "quantity": c.quantity, "value": c.value, "average_cost": c.average_cost,
        } for c in qs]  # fmt: skip
        if request.query_params.get("export") == "csv":
            keys = ["sku", "item_name", "unit", "quantity", "average_cost", "value"]
            return csv_export(
                request, "stock-valuation", keys, ([r[k] for k in keys] for r in rows)
            )
        total = sum((r["value"] for r in rows), Decimal(0))
        return Response({"total_value": f"{total:.2f}", "results": [
            {**r, "quantity": str(r["quantity"]), "value": str(r["value"]),
             "average_cost": str(r["average_cost"]) if r["average_cost"] is not None else None}
            for r in rows
        ]})  # fmt: skip


# --- Lots, serials, reservations, reorder rules --------------------------------------


class LotSerializer(serializers.ModelSerializer[Lot]):
    class Meta:
        model = Lot
        fields = ["id", "variant", "lot_number", "expiry_date"]
        read_only_fields = fields


@extend_schema(parameters=[OpenApiParameter("variant", OpenApiTypes.UUID)])
class LotViewSet(mixins.ListModelMixin, viewsets.GenericViewSet[Lot]):
    serializer_class = LotSerializer
    queryset = Lot.objects.none()
    permission_classes = [IsAuthenticated, ActionPermission]
    action_permissions = {"list": "inventory.view"}

    def get_queryset(self) -> QuerySet[Lot]:
        qs = Lot.objects.filter(organization_id=current_org_id(self.request))
        variant = uuid_param(self.request, "variant")
        return qs.filter(variant_id=variant) if variant else qs


class SerialNumberSerializer(serializers.ModelSerializer[SerialNumber]):
    location_code = serializers.SerializerMethodField()

    class Meta:
        model = SerialNumber
        fields = ["id", "variant", "serial", "status", "location", "location_code", "updated_at"]
        read_only_fields = fields

    def get_location_code(self, obj: SerialNumber) -> str | None:
        return str(obj.location) if obj.location else None


@extend_schema(
    parameters=[
        OpenApiParameter("variant", OpenApiTypes.UUID),
        OpenApiParameter("status", str),
        OpenApiParameter("search", str),
    ]
)
class SerialNumberViewSet(mixins.ListModelMixin, viewsets.GenericViewSet[SerialNumber]):
    serializer_class = SerialNumberSerializer
    queryset = SerialNumber.objects.none()
    permission_classes = [IsAuthenticated, ActionPermission]
    action_permissions = {"list": "inventory.view"}

    def get_queryset(self) -> QuerySet[SerialNumber]:
        allowed = scoped_warehouses(self.request.user, "inventory.view")
        qs = SerialNumber.objects.filter(organization_id=current_org_id(self.request)).filter(
            Q(location__isnull=True) | Q(location__warehouse__in=allowed)
        )
        variant = uuid_param(self.request, "variant")
        if variant:
            qs = qs.filter(variant_id=variant)
        if self.request.query_params.get("status"):
            qs = qs.filter(status=self.request.query_params["status"])
        search = (self.request.query_params.get("search") or "").strip()
        if search:
            qs = qs.filter(serial__icontains=search)
        return qs.select_related("location__warehouse")


class ReservationSerializer(ItemFields, serializers.ModelSerializer[StockReservation]):
    warehouse = OrganizationScopedPKField(queryset=Warehouse.objects.all())
    location = location_field(required=False, allow_null=True)
    variant = variant_field()
    lot_number = serializers.CharField(required=False, allow_blank=True, write_only=True)
    lot_label = serializers.CharField(source="lot.lot_number", read_only=True, default=None)
    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True)
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = StockReservation
        fields = [
            "id", "warehouse", "warehouse_code", "location", "variant", "sku", "item_name",
            "unit", "tracking", "lot_number", "lot_label", "quantity", "status", "reference",
            "note", "created_by_name", "created_at",
        ]  # fmt: skip
        read_only_fields = ["id", "status", "created_at"]

    def get_created_by_name(self, obj: StockReservation) -> str | None:
        return _name(obj.created_by)


@extend_schema(
    parameters=[OpenApiParameter("warehouse", OpenApiTypes.UUID), OpenApiParameter("status", str)]
)
class ReservationViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin,
    viewsets.GenericViewSet[StockReservation],
):  # fmt: skip
    serializer_class = ReservationSerializer
    queryset = StockReservation.objects.none()
    permission_classes = [IsAuthenticated, ActionPermission]
    action_permissions = {
        "list": "inventory.view",
        "retrieve": "inventory.view",
        "create": "inventory.reserve",
        "release": "inventory.reserve",
    }

    def get_queryset(self) -> QuerySet[StockReservation]:
        qs = StockReservation.objects.filter(
            warehouse__in=scoped_warehouses(self.request.user, "inventory.view")
        )
        warehouse = uuid_param(self.request, "warehouse")
        if warehouse:
            qs = qs.filter(warehouse_id=warehouse)
        if self.request.query_params.get("status"):
            qs = qs.filter(status=self.request.query_params["status"])
        return qs.select_related("warehouse", "lot", "created_by", "variant__product__base_unit")

    def perform_create(self, serializer: Any) -> None:
        data = serializer.validated_data
        warehouse = data["warehouse"]
        require_scope(self.request.user, "inventory.reserve", warehouse=warehouse)
        location = data.get("location") or services.default_location(warehouse)
        if location.warehouse_id != warehouse.pk:
            raise serializers.ValidationError({"location": "Choose a location in this warehouse."})
        lot = services.resolve_lot(data["variant"], data.get("lot_number", ""), create=False)
        reservation = services.reserve(
            location=location, variant=data["variant"], quantity=data["quantity"],
            reference=data["reference"], note=data.get("note", ""), lot=lot,
            user=self.request.user,
        )  # fmt: skip
        serializer.instance = reservation
        record_event("stock_reservation.created", actor=self.request.user, entity=reservation,
                     branch_id=warehouse.branch_id, request=self.request,
                     metadata={"quantity": str(reservation.quantity),
                               "reference": reservation.reference})  # fmt: skip

    @extend_schema(request=None)
    @action(detail=True, methods=["post"])
    def release(self, request: Request, pk: Any = None) -> Response:
        reservation = self.get_object()
        require_scope(request.user, "inventory.reserve", warehouse=reservation.warehouse)
        services.release(reservation, user=request.user)
        record_event("stock_reservation.released", actor=request.user, entity=reservation,
                     branch_id=reservation.warehouse.branch_id, request=request)  # fmt: skip
        return Response(self.get_serializer(self.get_queryset().get(pk=reservation.pk)).data)


class ReorderRuleSerializer(ItemFields, serializers.ModelSerializer[ReorderRule]):
    warehouse = OrganizationScopedPKField(queryset=Warehouse.objects.all())
    variant = variant_field()
    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True)

    class Meta:
        model = ReorderRule
        fields = ["id", "warehouse", "warehouse_code", "variant", "sku", "item_name", "unit",
                  "tracking", "min_quantity", "reorder_quantity"]  # fmt: skip
        read_only_fields = ["id"]

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        for key in ("min_quantity", "reorder_quantity"):
            if key in attrs and attrs[key] < 0:
                raise serializers.ValidationError({key: "Cannot be negative."})
        if self.instance is not None:
            for key in ("warehouse", "variant"):
                if key in attrs and attrs[key] != getattr(self.instance, key):
                    raise serializers.ValidationError({key: "Cannot be changed."})
        elif ReorderRule.objects.filter(warehouse=attrs["warehouse"],
                                        variant=attrs["variant"]).exists():  # fmt: skip
            raise serializers.ValidationError("This item already has a rule for this warehouse.")
        return attrs


@extend_schema(
    parameters=[OpenApiParameter("warehouse", OpenApiTypes.UUID), OpenApiParameter("search", str)]
)
class ReorderRuleViewSet(
    mixins.ListModelMixin, mixins.CreateModelMixin, mixins.UpdateModelMixin,
    mixins.DestroyModelMixin, viewsets.GenericViewSet[ReorderRule],
):  # fmt: skip
    serializer_class = ReorderRuleSerializer
    queryset = ReorderRule.objects.none()
    permission_classes = [IsAuthenticated, ActionPermission]
    action_permissions = {"list": "inventory.view", "create": "inventory.adjust",
                          "update": "inventory.adjust", "partial_update": "inventory.adjust",
                          "destroy": "inventory.adjust"}  # fmt: skip

    def get_queryset(self) -> QuerySet[ReorderRule]:
        code = "inventory.view" if self.action == "list" else "inventory.adjust"
        qs = ReorderRule.objects.filter(warehouse__in=scoped_warehouses(self.request.user, code))
        warehouse = uuid_param(self.request, "warehouse")
        if warehouse:
            qs = qs.filter(warehouse_id=warehouse)
        qs = _variant_search(qs, self.request)
        return qs.select_related("warehouse", "variant__product__base_unit").order_by(
            "variant__sku"
        )

    def perform_create(self, serializer: Any) -> None:
        warehouse = serializer.validated_data["warehouse"]
        require_scope(self.request.user, "inventory.adjust", warehouse=warehouse)
        rule = serializer.save(organization_id=warehouse.organization_id)
        record_event("reorder_rule.created", actor=self.request.user, entity=rule,
                     request=self.request, metadata={"values": serializer.data})  # fmt: skip

    def perform_update(self, serializer: Any) -> None:
        rule = serializer.save()
        record_event("reorder_rule.updated", actor=self.request.user, entity=rule,
                     request=self.request, metadata={"values": serializer.data})  # fmt: skip

    def perform_destroy(self, instance: ReorderRule) -> None:
        record_event("reorder_rule.deleted", actor=self.request.user, entity=instance,
                     request=self.request)  # fmt: skip
        instance.delete()


# --- Transfers -----------------------------------------------------------------------


class TransferLineSerializer(CostHidingMixin, ItemFields, serializers.Serializer[Any]):
    id = serializers.UUIDField(read_only=True)
    variant = serializers.UUIDField(source="variant_id", read_only=True)
    from_location = serializers.UUIDField(source="from_location_id", read_only=True)
    from_location_code = serializers.CharField(source="from_location.code", read_only=True)
    lot_number = serializers.CharField(source="lot.lot_number", read_only=True, default=None)
    quantity = qty_field(read_only=True)
    serials = serializers.ListField(child=serializers.CharField(), read_only=True)
    dispatched_quantity = qty_field(read_only=True)
    received_quantity = qty_field(read_only=True)
    in_transit = qty_field(read_only=True)
    unit_cost = price_field(read_only=True)


class TransferSerializer(serializers.ModelSerializer[StockTransfer]):
    from_warehouse_code = serializers.CharField(source="from_warehouse.code", read_only=True)
    to_warehouse_code = serializers.CharField(source="to_warehouse.code", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    created_by_name = serializers.SerializerMethodField()
    approved_by_name = serializers.SerializerMethodField()
    dispatched_by_name = serializers.SerializerMethodField()
    lines = TransferLineSerializer(many=True, read_only=True)

    class Meta:
        model = StockTransfer
        fields = [
            "id", "number", "status", "status_label", "from_warehouse", "from_warehouse_code",
            "to_warehouse", "to_warehouse_code", "note", "created_by_name", "approved_by_name",
            "approved_at", "dispatched_by_name", "dispatched_at", "created_at", "lines",
        ]  # fmt: skip
        read_only_fields = fields

    def get_created_by_name(self, obj: StockTransfer) -> str | None:
        return _name(obj.created_by)

    def get_approved_by_name(self, obj: StockTransfer) -> str | None:
        return _name(obj.approved_by)

    def get_dispatched_by_name(self, obj: StockTransfer) -> str | None:
        return _name(obj.dispatched_by)


class TransferLineInput(serializers.Serializer[Any]):
    variant = variant_field()
    quantity = qty_field()
    from_location = location_field(required=False, allow_null=True)
    lot_number = serializers.CharField(required=False, allow_blank=True, max_length=60)
    serials = serializers.ListField(child=serializers.CharField(max_length=80), required=False)


class TransferCreateSerializer(serializers.Serializer[Any]):
    from_warehouse = OrganizationScopedPKField(queryset=Warehouse.objects.all())
    to_warehouse = OrganizationScopedPKField(queryset=Warehouse.objects.all())
    note = serializers.CharField(required=False, allow_blank=True, max_length=255)
    lines = LineListField(child=TransferLineInput())


class ReceiveLineInput(serializers.Serializer[Any]):
    line = serializers.UUIDField()
    quantity = qty_field()
    serials = serializers.ListField(child=serializers.CharField(max_length=80), required=False)


class TransferReceiveSerializer(serializers.Serializer[Any]):
    location = location_field(required=False, allow_null=True)
    lines = LineListField(child=ReceiveLineInput())


DOC_PARAMS = [
    OpenApiParameter("warehouse", OpenApiTypes.UUID),
    OpenApiParameter("status", str, description="Comma-separated statuses"),
    OpenApiParameter("search", str, description="Document number"),
]


class DestinationSerializer(serializers.ModelSerializer[Warehouse]):
    class Meta:
        model = Warehouse
        fields = ["id", "code", "name", "branch"]


@extend_schema(parameters=DOC_PARAMS)
class StockTransferViewSet(WarehouseDocumentViewSet):
    queryset = StockTransfer.objects.none()
    serializer_class = TransferSerializer
    warehouse_fields = ("from_warehouse", "to_warehouse")
    audit_prefix = "stock_transfer"
    action_permissions = {
        "list": "inventory.view", "retrieve": "inventory.view", "create": "inventory.transfer",
        "approve": "inventory.approve", "dispatch_transfer": "inventory.transfer",
        "receive": "inventory.receive", "cancel": "inventory.transfer",
        "destinations": "inventory.transfer",
    }  # fmt: skip

    def select_related_fields(self) -> list[str]:
        return [*super().select_related_fields(), "approved_by", "dispatched_by"]

    @extend_schema(responses=DestinationSerializer(many=True))
    @action(detail=False, methods=["get"], pagination_class=None)
    def destinations(self, request: Request) -> Response:
        """Every active warehouse in the organization: stock can be sent anywhere,
        even where the sender has no access. Receiving is still checked there."""
        warehouses = Warehouse.objects.filter(
            organization_id=current_org_id(request), is_active=True
        ).order_by("code")
        return Response(DestinationSerializer(warehouses, many=True).data)

    def get_queryset(self) -> QuerySet[Any]:
        qs = super().get_queryset()
        if self.action != "list":
            qs = qs.prefetch_related("lines__variant__product__base_unit", "lines__lot",
                                     "lines__from_location")  # fmt: skip
        return qs

    @extend_schema(request=TransferCreateSerializer, responses=TransferSerializer)
    def create(self, request: Request) -> Response:
        body = TransferCreateSerializer(data=request.data, context={"request": request})
        body.is_valid(raise_exception=True)
        data = body.validated_data
        self.check_warehouse("inventory.transfer", data["from_warehouse"])
        transfer = documents.create_transfer(
            from_warehouse=data["from_warehouse"], to_warehouse=data["to_warehouse"],
            note=data.get("note", ""), user=request.user,
            lines=[documents.TransferLineInput(
                variant=ln["variant"], quantity=ln["quantity"],
                from_location=ln.get("from_location"), lot_number=ln.get("lot_number", ""),
                serials=ln.get("serials", []),
            ) for ln in data["lines"]],
        )  # fmt: skip
        out = self.get_serializer(self.get_queryset().get(pk=transfer.pk)).data
        self.audit_created(transfer, data["from_warehouse"], {"lines": len(data["lines"])})
        return Response(out, status=201)

    @extend_schema(request=None, responses=TransferSerializer)
    @action(detail=True, methods=["post"])
    def approve(self, request: Request, pk: Any = None) -> Response:
        t = self.get_object()
        return self.run(
            t,
            code="inventory.approve",
            warehouse=t.from_warehouse,
            event="approved",
            step=lambda: documents.approve_transfer(t, user=request.user),
        )

    @extend_schema(request=None, responses=TransferSerializer)
    @action(detail=True, methods=["post"], url_path="dispatch")
    def dispatch_transfer(self, request: Request, pk: Any = None) -> Response:
        t = self.get_object()
        return self.run(
            t,
            code="inventory.transfer",
            warehouse=t.from_warehouse,
            event="dispatched",
            step=lambda: documents.dispatch_transfer(t, user=request.user),
        )

    @extend_schema(request=TransferReceiveSerializer, responses=TransferSerializer)
    @action(detail=True, methods=["post"])
    def receive(self, request: Request, pk: Any = None) -> Response:
        t = self.get_object()
        body = TransferReceiveSerializer(data=request.data, context={"request": request})
        body.is_valid(raise_exception=True)
        data = body.validated_data
        receipts = [documents.ReceiptInput(ln["line"], ln["quantity"], ln.get("serials", []))
                    for ln in data["lines"]]  # fmt: skip
        return self.run(
            t, code="inventory.receive", warehouse=t.to_warehouse, event="received",
            metadata={"lines": [{"line": str(r.line_id), "quantity": str(r.quantity)}
                                for r in receipts]},
            step=lambda: documents.receive_transfer(
                t, receipts=receipts, user=request.user, location=data.get("location")),
        )  # fmt: skip

    @extend_schema(request=None, responses=TransferSerializer)
    @action(detail=True, methods=["post"])
    def cancel(self, request: Request, pk: Any = None) -> Response:
        t = self.get_object()
        return self.run(
            t,
            code="inventory.transfer",
            warehouse=t.from_warehouse,
            event="cancelled",
            step=lambda: documents.cancel_transfer(t, user=request.user),
        )


# --- Adjustments ---------------------------------------------------------------------


class AdjustmentLineSerializer(CostHidingMixin, ItemFields, serializers.Serializer[Any]):
    id = serializers.UUIDField(read_only=True)
    variant = serializers.UUIDField(source="variant_id", read_only=True)
    location = serializers.UUIDField(source="location_id", read_only=True)
    location_code = serializers.CharField(source="location.code", read_only=True)
    lot_number = serializers.CharField(read_only=True)
    quantity = qty_field(read_only=True)
    unit_cost = price_field(read_only=True, allow_null=True)
    serials = serializers.ListField(child=serializers.CharField(), read_only=True)


class AdjustmentSerializer(serializers.ModelSerializer[StockAdjustment]):
    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    reason_label = serializers.CharField(source="get_reason_display", read_only=True)
    created_by_name = serializers.SerializerMethodField()
    decided_by_name = serializers.SerializerMethodField()
    lines = AdjustmentLineSerializer(many=True, read_only=True)

    class Meta:
        model = StockAdjustment
        fields = [
            "id", "number", "warehouse", "warehouse_code", "reason", "reason_label", "status",
            "status_label", "note", "created_by_name", "decided_by_name", "decided_at",
            "created_at", "lines",
        ]  # fmt: skip
        read_only_fields = fields

    def get_created_by_name(self, obj: StockAdjustment) -> str | None:
        return _name(obj.created_by)

    def get_decided_by_name(self, obj: StockAdjustment) -> str | None:
        return _name(obj.decided_by)


class AdjustmentLineInput(serializers.Serializer[Any]):
    variant = variant_field()
    quantity = qty_field()
    location = location_field(required=False, allow_null=True)
    lot_number = serializers.CharField(required=False, allow_blank=True, max_length=60)
    unit_cost = price_field(required=False, allow_null=True)
    serials = serializers.ListField(child=serializers.CharField(max_length=80), required=False)


class AdjustmentCreateSerializer(serializers.Serializer[Any]):
    warehouse = OrganizationScopedPKField(queryset=Warehouse.objects.all())
    reason = serializers.ChoiceField(choices=AdjustmentReason.choices)
    note = serializers.CharField(required=False, allow_blank=True, max_length=255)
    submit = serializers.BooleanField(required=False, default=False)
    lines = LineListField(child=AdjustmentLineInput())


@extend_schema(parameters=DOC_PARAMS)
class StockAdjustmentViewSet(WarehouseDocumentViewSet):
    queryset = StockAdjustment.objects.none()
    serializer_class = AdjustmentSerializer
    audit_prefix = "stock_adjustment"
    action_permissions = {
        "list": "inventory.view", "retrieve": "inventory.view", "create": "inventory.adjust",
        "submit": "inventory.adjust", "approve": "inventory.approve",
        "reject": "inventory.approve",
    }  # fmt: skip

    def select_related_fields(self) -> list[str]:
        return [*super().select_related_fields(), "decided_by"]

    def get_queryset(self) -> QuerySet[Any]:
        qs = super().get_queryset()
        if self.action != "list":
            qs = qs.prefetch_related("lines__variant__product__base_unit", "lines__location")
        return qs

    @extend_schema(request=AdjustmentCreateSerializer, responses=AdjustmentSerializer)
    def create(self, request: Request) -> Response:
        body = AdjustmentCreateSerializer(data=request.data, context={"request": request})
        body.is_valid(raise_exception=True)
        data = body.validated_data
        warehouse = data["warehouse"]
        self.check_warehouse("inventory.adjust", warehouse)
        from django.db import transaction

        with transaction.atomic():
            adjustment = documents.create_adjustment(
                warehouse=warehouse, reason=data["reason"], note=data.get("note", ""),
                user=request.user,
                lines=[documents.AdjustmentLineInput(
                    variant=ln["variant"], quantity=ln["quantity"], location=ln.get("location"),
                    lot_number=ln.get("lot_number", ""), unit_cost=ln.get("unit_cost"),
                    serials=ln.get("serials", []),
                ) for ln in data["lines"]],
            )  # fmt: skip
            if data["submit"]:
                documents.submit_adjustment(adjustment, user=request.user)
        self.audit_created(adjustment, warehouse, {"reason": data["reason"],
                                                   "lines": len(data["lines"])})  # fmt: skip
        return Response(self.get_serializer(self.get_queryset().get(pk=adjustment.pk)).data,
                        status=201)  # fmt: skip

    @extend_schema(request=None, responses=AdjustmentSerializer)
    @action(detail=True, methods=["post"])
    def submit(self, request: Request, pk: Any = None) -> Response:
        a = self.get_object()
        return self.run(
            a,
            code="inventory.adjust",
            warehouse=a.warehouse,
            event="submitted",
            step=lambda: documents.submit_adjustment(a, user=request.user),
        )

    @extend_schema(request=None, responses=AdjustmentSerializer)
    @action(detail=True, methods=["post"])
    def approve(self, request: Request, pk: Any = None) -> Response:
        a = self.get_object()
        return self.run(a, code="inventory.approve", warehouse=a.warehouse, event="approved",
                        step=lambda: documents.decide_adjustment(a, user=request.user,
                                                                 approve=True))  # fmt: skip

    @extend_schema(request=None, responses=AdjustmentSerializer)
    @action(detail=True, methods=["post"])
    def reject(self, request: Request, pk: Any = None) -> Response:
        a = self.get_object()
        return self.run(a, code="inventory.approve", warehouse=a.warehouse, event="rejected",
                        step=lambda: documents.decide_adjustment(a, user=request.user,
                                                                 approve=False))  # fmt: skip


# --- Stocktakes ----------------------------------------------------------------------


class StocktakeLineSerializer(ItemFields, serializers.ModelSerializer[StocktakeLine]):
    location_code = serializers.CharField(source="location.code", read_only=True)
    lot_number = serializers.CharField(source="lot.lot_number", read_only=True, default=None)
    variance = serializers.SerializerMethodField()

    class Meta:
        model = StocktakeLine
        fields = ["id", "variant", "sku", "item_name", "unit", "tracking", "location",
                  "location_code", "lot", "lot_number", "expected_quantity", "counted_quantity",
                  "variance", "posted_variance"]  # fmt: skip
        read_only_fields = fields

    def get_variance(self, obj: StocktakeLine) -> str | None:
        if obj.counted_quantity is None:
            return None
        return str(obj.counted_quantity - obj.expected_quantity)


class StocktakeSerializer(serializers.ModelSerializer[Stocktake]):
    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True)
    location_code = serializers.CharField(source="location.code", read_only=True, default=None)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    created_by_name = serializers.SerializerMethodField()
    posted_by_name = serializers.SerializerMethodField()
    lines = StocktakeLineSerializer(many=True, read_only=True)

    class Meta:
        model = Stocktake
        fields = ["id", "number", "warehouse", "warehouse_code", "location", "location_code",
                  "status", "status_label", "note", "created_by_name", "posted_by_name",
                  "posted_at", "created_at", "lines"]  # fmt: skip
        read_only_fields = fields

    def get_created_by_name(self, obj: Stocktake) -> str | None:
        return _name(obj.created_by)

    def get_posted_by_name(self, obj: Stocktake) -> str | None:
        return _name(obj.posted_by)


class StocktakeCreateSerializer(serializers.Serializer[Any]):
    warehouse = OrganizationScopedPKField(queryset=Warehouse.objects.all())
    location = location_field(required=False, allow_null=True)
    note = serializers.CharField(required=False, allow_blank=True, max_length=255)


class CountInput(serializers.Serializer[Any]):
    line = serializers.UUIDField()
    counted_quantity = qty_field(allow_null=True)


class CountsSerializer(serializers.Serializer[Any]):
    counts = LineListField(child=CountInput())


class AddLineSerializer(serializers.Serializer[Any]):
    variant = variant_field()
    location = location_field(required=False, allow_null=True)
    lot_number = serializers.CharField(required=False, allow_blank=True, max_length=60)
    counted_quantity = qty_field()


@extend_schema(parameters=DOC_PARAMS)
class StocktakeViewSet(WarehouseDocumentViewSet):
    queryset = Stocktake.objects.none()
    serializer_class = StocktakeSerializer
    audit_prefix = "stocktake"
    action_permissions = {
        "list": "inventory.view", "retrieve": "inventory.view", "create": "inventory.stocktake",
        "counts": "inventory.stocktake", "add_line": "inventory.stocktake",
        "post_count": "inventory.approve", "cancel": "inventory.stocktake",
    }  # fmt: skip

    def select_related_fields(self) -> list[str]:
        return [*super().select_related_fields(), "location", "posted_by"]

    def get_queryset(self) -> QuerySet[Any]:
        qs = super().get_queryset()
        if self.action != "list":
            qs = qs.prefetch_related("lines__variant__product__base_unit", "lines__location",
                                     "lines__lot")  # fmt: skip
        return qs

    @extend_schema(request=StocktakeCreateSerializer, responses=StocktakeSerializer)
    def create(self, request: Request) -> Response:
        body = StocktakeCreateSerializer(data=request.data, context={"request": request})
        body.is_valid(raise_exception=True)
        data = body.validated_data
        self.check_warehouse("inventory.stocktake", data["warehouse"])
        stocktake = documents.start_stocktake(
            warehouse=data["warehouse"], location=data.get("location"),
            note=data.get("note", ""), user=request.user,
        )  # fmt: skip
        self.audit_created(stocktake, data["warehouse"], {"lines": stocktake.lines.count()})
        return Response(self.get_serializer(self.get_queryset().get(pk=stocktake.pk)).data,
                        status=201)  # fmt: skip

    @extend_schema(request=CountsSerializer, responses=StocktakeSerializer)
    @action(detail=True, methods=["post"])
    def counts(self, request: Request, pk: Any = None) -> Response:
        s = self.get_object()
        self.check_warehouse("inventory.stocktake", s.warehouse)
        body = CountsSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        documents.record_counts(
            s, {str(c["line"]): c["counted_quantity"] for c in body.validated_data["counts"]}
        )
        return Response(self.get_serializer(self.get_queryset().get(pk=s.pk)).data)

    @extend_schema(request=AddLineSerializer, responses=StocktakeSerializer)
    @action(detail=True, methods=["post"], url_path="add-line")
    def add_line(self, request: Request, pk: Any = None) -> Response:
        s = self.get_object()
        self.check_warehouse("inventory.stocktake", s.warehouse)
        body = AddLineSerializer(data=request.data, context={"request": request})
        body.is_valid(raise_exception=True)
        data = body.validated_data
        documents.add_stocktake_line(
            s, variant=data["variant"], counted_quantity=data["counted_quantity"],
            location=data.get("location"), lot_number=data.get("lot_number", ""),
        )  # fmt: skip
        return Response(self.get_serializer(self.get_queryset().get(pk=s.pk)).data)

    @extend_schema(request=None, responses=StocktakeSerializer)
    @action(detail=True, methods=["post"], url_path="post")
    def post_count(self, request: Request, pk: Any = None) -> Response:
        s = self.get_object()
        return self.run(
            s,
            code="inventory.approve",
            warehouse=s.warehouse,
            event="posted",
            step=lambda: documents.post_stocktake(s, user=request.user),
        )

    @extend_schema(request=None, responses=StocktakeSerializer)
    @action(detail=True, methods=["post"])
    def cancel(self, request: Request, pk: Any = None) -> Response:
        s = self.get_object()
        return self.run(
            s,
            code="inventory.stocktake",
            warehouse=s.warehouse,
            event="cancelled",
            step=lambda: documents.cancel_stocktake(s, user=request.user),
        )
