"""Purchasing API: policy, purchase requests, orders, goods receipts, supplier
invoices and supplier returns. Documents are scoped to the warehouse they are for."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from django.db import transaction
from django.db.models import QuerySet
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.permissions import ActionPermission, current_org_id
from apps.audit.services import diff, record_event
from apps.catalog.models import UnitOfMeasure
from apps.core.serializers import OrganizationScopedPKField, uuid_param
from apps.inventory.api import DOC_PARAMS, ItemFields, location_field, variant_field
from apps.inventory.api_base import (
    CostHidingMixin,
    LineListField,
    WarehouseDocumentViewSet,
    price_field,
    qty_field,
)
from apps.organizations.models import Warehouse
from apps.suppliers.models import Supplier

from . import services
from .models import (
    GoodsReceipt,
    PurchaseOrder,
    PurchaseRequest,
    PurchasingPolicy,
    SupplierInvoice,
    SupplierReturn,
)


def _name(user: Any) -> str | None:
    return None if user is None else (user.get_full_name() or user.get_username())


# --- Policy ------------------------------------------------------------------------


class PolicySerializer(serializers.ModelSerializer[PurchasingPolicy]):
    class Meta:
        model = PurchasingPolicy
        fields = ["approval_threshold", "price_tolerance_percent", "updated_at"]
        read_only_fields = ["updated_at"]

    def validate_approval_threshold(self, value: Any) -> Any:
        if value < 0:
            raise serializers.ValidationError("Cannot be negative.")
        return value

    def validate_price_tolerance_percent(self, value: Any) -> Any:
        if not 0 <= value <= 100:
            raise serializers.ValidationError("Use 0 to 100.")
        return value


class PurchasingPolicyView(APIView):
    """Approval threshold and invoice price tolerance for the organization."""

    permission_classes = [IsAuthenticated, ActionPermission]
    action_permissions = {"get": "purchasing.view", "patch": "purchasing.approve"}
    organization_wide_actions = {"patch"}
    serializer_class = PolicySerializer

    def get(self, request: Request) -> Response:
        return Response(PolicySerializer(services.policy_for(current_org_id(request))).data)

    def patch(self, request: Request) -> Response:
        policy = services.policy_for(current_org_id(request))
        before = PolicySerializer(policy).data
        serializer = PolicySerializer(policy, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        record_event("purchasing_policy.updated", actor=request.user, request=request,
                     entity_type="purchasing.purchasingpolicy",
                     entity_id=str(policy.pk),
                     metadata={"changes": diff(before, serializer.data)})  # fmt: skip
        return Response(serializer.data)


# --- Purchase requests -------------------------------------------------------------


class RequestLineSerializer(ItemFields, serializers.Serializer[Any]):
    id = serializers.UUIDField(read_only=True)
    variant = serializers.UUIDField(source="variant_id", read_only=True)
    quantity = qty_field(read_only=True)
    note = serializers.CharField(read_only=True)


class PurchaseRequestSerializer(serializers.ModelSerializer[PurchaseRequest]):
    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    created_by_name = serializers.SerializerMethodField()
    decided_by_name = serializers.SerializerMethodField()
    purchase_order_number = serializers.CharField(
        source="purchase_order.number", read_only=True, default=None
    )
    lines = RequestLineSerializer(many=True, read_only=True)

    class Meta:
        model = PurchaseRequest
        fields = ["id", "number", "warehouse", "warehouse_code", "status", "status_label",
                  "needed_by", "note", "created_by_name", "decided_by_name", "decided_at",
                  "purchase_order", "purchase_order_number", "created_at", "lines"]  # fmt: skip
        read_only_fields = fields

    def get_created_by_name(self, obj: PurchaseRequest) -> str | None:
        return _name(obj.created_by)

    def get_decided_by_name(self, obj: PurchaseRequest) -> str | None:
        return _name(obj.decided_by)


class RequestLineInput(serializers.Serializer[Any]):
    variant = variant_field()
    quantity = qty_field()
    note = serializers.CharField(required=False, allow_blank=True, max_length=255)


class RequestCreateSerializer(serializers.Serializer[Any]):
    warehouse = OrganizationScopedPKField(queryset=Warehouse.objects.all())
    needed_by = serializers.DateField(required=False, allow_null=True)
    note = serializers.CharField(required=False, allow_blank=True, max_length=255)
    submit = serializers.BooleanField(required=False, default=False)
    lines = LineListField(child=RequestLineInput())


class ConvertSerializer(serializers.Serializer[Any]):
    supplier = OrganizationScopedPKField(queryset=Supplier.objects.all())


@extend_schema(parameters=DOC_PARAMS)
class PurchaseRequestViewSet(WarehouseDocumentViewSet):
    queryset = PurchaseRequest.objects.none()
    serializer_class = PurchaseRequestSerializer
    view_permission = "purchasing.view"
    audit_prefix = "purchase_request"
    action_permissions = {
        "list": "purchasing.view", "retrieve": "purchasing.view", "create": "purchasing.create",
        "submit": "purchasing.create", "approve": "purchasing.approve",
        "reject": "purchasing.approve", "convert": "purchasing.create",
    }  # fmt: skip

    def select_related_fields(self) -> list[str]:
        return [*super().select_related_fields(), "decided_by", "purchase_order"]

    def get_queryset(self) -> QuerySet[Any]:
        qs = super().get_queryset()
        if self.action != "list":
            qs = qs.prefetch_related("lines__variant__product__base_unit")
        return qs

    @extend_schema(request=RequestCreateSerializer, responses=PurchaseRequestSerializer)
    def create(self, request: Request) -> Response:
        body = RequestCreateSerializer(data=request.data, context={"request": request})
        body.is_valid(raise_exception=True)
        data = body.validated_data
        self.check_warehouse("purchasing.create", data["warehouse"])
        with transaction.atomic():
            pr = services.create_request(
                warehouse=data["warehouse"], needed_by=data.get("needed_by"),
                note=data.get("note", ""), user=request.user,
                lines=[services.RequestLineInput(ln["variant"], ln["quantity"],
                                                 ln.get("note", "")) for ln in data["lines"]],
            )  # fmt: skip
            if data["submit"]:
                services.submit_request(pr, user=request.user)
        self.audit_created(pr, data["warehouse"], {"lines": len(data["lines"])})
        return Response(self.get_serializer(self.get_queryset().get(pk=pr.pk)).data, status=201)

    @extend_schema(request=None, responses=PurchaseRequestSerializer)
    @action(detail=True, methods=["post"])
    def submit(self, request: Request, pk: Any = None) -> Response:
        pr = self.get_object()
        return self.run(
            pr,
            code="purchasing.create",
            warehouse=pr.warehouse,
            event="submitted",
            step=lambda: services.submit_request(pr, user=request.user),
        )

    @extend_schema(request=None, responses=PurchaseRequestSerializer)
    @action(detail=True, methods=["post"])
    def approve(self, request: Request, pk: Any = None) -> Response:
        pr = self.get_object()
        return self.run(
            pr,
            code="purchasing.approve",
            warehouse=pr.warehouse,
            event="approved",
            step=lambda: services.decide_request(pr, user=request.user, approve=True),
        )

    @extend_schema(request=None, responses=PurchaseRequestSerializer)
    @action(detail=True, methods=["post"])
    def reject(self, request: Request, pk: Any = None) -> Response:
        pr = self.get_object()
        return self.run(pr, code="purchasing.approve", warehouse=pr.warehouse, event="rejected",
                        step=lambda: services.decide_request(pr, user=request.user,
                                                             approve=False))  # fmt: skip

    @extend_schema(request=ConvertSerializer, responses=PurchaseRequestSerializer)
    @action(detail=True, methods=["post"])
    def convert(self, request: Request, pk: Any = None) -> Response:
        pr = self.get_object()
        body = ConvertSerializer(data=request.data, context={"request": request})
        body.is_valid(raise_exception=True)
        supplier = body.validated_data["supplier"]

        def step() -> None:
            services.convert_request(pr, supplier=supplier, user=request.user)

        return self.run(pr, code="purchasing.create", warehouse=pr.warehouse, event="converted",
                        metadata={"supplier": str(supplier.pk)}, step=step)  # fmt: skip


# --- Purchase orders ---------------------------------------------------------------


class OrderLineSerializer(CostHidingMixin, ItemFields, serializers.Serializer[Any]):
    id = serializers.UUIDField(read_only=True)
    variant = serializers.UUIDField(source="variant_id", read_only=True)
    order_unit = serializers.UUIDField(source="unit_id", read_only=True)
    order_unit_code = serializers.CharField(source="unit.code", read_only=True)
    factor = serializers.DecimalField(max_digits=18, decimal_places=6, read_only=True)
    quantity = qty_field(read_only=True)
    unit_price = price_field(read_only=True)
    discount_percent = serializers.DecimalField(max_digits=5, decimal_places=2, read_only=True)
    net_unit_price = serializers.SerializerMethodField()
    line_total = serializers.SerializerMethodField()
    received_quantity = qty_field(read_only=True)
    rejected_quantity = qty_field(read_only=True)
    outstanding_quantity = qty_field(read_only=True)
    note = serializers.CharField(read_only=True)

    def get_net_unit_price(self, obj: Any) -> str:
        return str(services.net_unit_price(obj))

    def get_line_total(self, obj: Any) -> str:
        return str(services.line_total(obj))


class PurchaseOrderSerializer(CostHidingMixin, serializers.ModelSerializer[PurchaseOrder]):
    supplier_name = serializers.CharField(source="supplier.name", read_only=True)
    supplier_code = serializers.CharField(source="supplier.code", read_only=True)
    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    created_by_name = serializers.SerializerMethodField()
    approved_by_name = serializers.SerializerMethodField()
    total = serializers.SerializerMethodField()
    lines = OrderLineSerializer(many=True, read_only=True)

    class Meta:
        model = PurchaseOrder
        fields = ["id", "number", "supplier", "supplier_code", "supplier_name", "warehouse",
                  "warehouse_code", "status", "status_label", "currency", "exchange_rate",
                  "expected_date", "supplier_reference", "note", "total", "created_by_name",
                  "submitted_at", "approved_by_name", "approved_at", "auto_approved",
                  "created_at", "lines"]  # fmt: skip
        read_only_fields = fields

    def get_created_by_name(self, obj: PurchaseOrder) -> str | None:
        return _name(obj.created_by)

    def get_approved_by_name(self, obj: PurchaseOrder) -> str | None:
        return _name(obj.approved_by)

    def get_total(self, obj: PurchaseOrder) -> str:
        return f"{services.order_total(obj):.2f}"


class OrderLineInput(serializers.Serializer[Any]):
    variant = variant_field()
    unit = OrganizationScopedPKField(queryset=UnitOfMeasure.objects.all())
    quantity = qty_field()
    unit_price = price_field()
    discount_percent = serializers.DecimalField(max_digits=5, decimal_places=2, required=False,
                                                default=Decimal(0))  # fmt: skip
    note = serializers.CharField(required=False, allow_blank=True, max_length=255)


def _order_lines(rows: list[dict[str, Any]]) -> list[services.OrderLineInput]:
    return [services.OrderLineInput(r["variant"], r["unit"], r["quantity"], r["unit_price"],
                                    r.get("discount_percent", 0), r.get("note", ""))
            for r in rows]  # fmt: skip


class OrderCreateSerializer(serializers.Serializer[Any]):
    supplier = OrganizationScopedPKField(queryset=Supplier.objects.all())
    warehouse = OrganizationScopedPKField(queryset=Warehouse.objects.all())
    currency = serializers.CharField(required=False, max_length=3)
    exchange_rate = serializers.DecimalField(max_digits=18, decimal_places=6, required=False,
                                             default=Decimal(1))  # fmt: skip
    expected_date = serializers.DateField(required=False, allow_null=True)
    supplier_reference = serializers.CharField(required=False, allow_blank=True, max_length=60)
    note = serializers.CharField(required=False, allow_blank=True, max_length=255)
    submit = serializers.BooleanField(required=False, default=False)
    lines = LineListField(child=OrderLineInput())


class OrderLinesSerializer(serializers.Serializer[Any]):
    lines = LineListField(child=OrderLineInput())


class ReceiptLineInput(serializers.Serializer[Any]):
    line = serializers.UUIDField()
    quantity = qty_field(required=False, default=Decimal("0"))
    rejected_quantity = qty_field(required=False, default=Decimal("0"))
    rejection_reason = serializers.CharField(required=False, allow_blank=True, max_length=255)
    lot_number = serializers.CharField(required=False, allow_blank=True, max_length=60)
    expiry_date = serializers.DateField(required=False, allow_null=True)
    serials = serializers.ListField(child=serializers.CharField(max_length=80), required=False)


class ReceiveSerializer(serializers.Serializer[Any]):
    location = location_field(required=False, allow_null=True)
    freight = price_field(required=False, default=Decimal("0"))
    delivery_note = serializers.CharField(required=False, allow_blank=True, max_length=60)
    note = serializers.CharField(required=False, allow_blank=True, max_length=255)
    lines = LineListField(child=ReceiptLineInput())


@extend_schema(parameters=DOC_PARAMS)
class PurchaseOrderViewSet(WarehouseDocumentViewSet):
    queryset = PurchaseOrder.objects.none()
    serializer_class = PurchaseOrderSerializer
    view_permission = "purchasing.view"
    audit_prefix = "purchase_order"
    action_permissions = {
        "list": "purchasing.view", "retrieve": "purchasing.view", "create": "purchasing.create",
        "set_lines": "purchasing.create", "submit": "purchasing.create",
        "approve": "purchasing.approve", "reject": "purchasing.approve",
        "cancel": "purchasing.create", "close": "purchasing.approve",
        "receive": "purchasing.receive",
    }  # fmt: skip

    def select_related_fields(self) -> list[str]:
        return [*super().select_related_fields(), "supplier", "approved_by"]

    def get_queryset(self) -> QuerySet[Any]:
        qs = (
            super()
            .get_queryset()
            .prefetch_related("lines__variant__product__base_unit", "lines__unit")
        )
        supplier = uuid_param(self.request, "supplier")
        return qs.filter(supplier_id=supplier) if supplier else qs

    @extend_schema(request=OrderCreateSerializer, responses=PurchaseOrderSerializer)
    def create(self, request: Request) -> Response:
        body = OrderCreateSerializer(data=request.data, context={"request": request})
        body.is_valid(raise_exception=True)
        data = body.validated_data
        self.check_warehouse("purchasing.create", data["warehouse"])
        with transaction.atomic():
            order = services.create_order(
                supplier=data["supplier"], warehouse=data["warehouse"],
                currency=data.get("currency"), exchange_rate=data["exchange_rate"],
                expected_date=data.get("expected_date"), note=data.get("note", ""),
                supplier_reference=data.get("supplier_reference", ""),
                lines=_order_lines(data["lines"]), user=request.user,
            )  # fmt: skip
            if data["submit"]:
                services.submit_order(order, user=request.user)
        self.audit_created(order, data["warehouse"], {"lines": len(data["lines"])})
        return Response(self.get_serializer(self.get_queryset().get(pk=order.pk)).data,
                        status=201)  # fmt: skip

    @extend_schema(request=OrderLinesSerializer, responses=PurchaseOrderSerializer)
    @action(detail=True, methods=["put"], url_path="lines")
    def set_lines(self, request: Request, pk: Any = None) -> Response:
        order = self.get_object()
        body = OrderLinesSerializer(data=request.data, context={"request": request})
        body.is_valid(raise_exception=True)
        lines = _order_lines(body.validated_data["lines"])
        return self.run(order, code="purchasing.create", warehouse=order.warehouse,
                        event="lines_changed", metadata={"lines": len(lines)},
                        step=lambda: services.replace_order_lines(order, lines,
                                                                  user=request.user))  # fmt: skip

    @extend_schema(request=None, responses=PurchaseOrderSerializer)
    @action(detail=True, methods=["post"])
    def submit(self, request: Request, pk: Any = None) -> Response:
        o = self.get_object()
        return self.run(
            o,
            code="purchasing.create",
            warehouse=o.warehouse,
            event="submitted",
            step=lambda: services.submit_order(o, user=request.user),
        )

    @extend_schema(request=None, responses=PurchaseOrderSerializer)
    @action(detail=True, methods=["post"])
    def approve(self, request: Request, pk: Any = None) -> Response:
        o = self.get_object()
        return self.run(
            o,
            code="purchasing.approve",
            warehouse=o.warehouse,
            event="approved",
            step=lambda: services.decide_order(o, user=request.user, approve=True),
        )

    @extend_schema(request=None, responses=PurchaseOrderSerializer)
    @action(detail=True, methods=["post"])
    def reject(self, request: Request, pk: Any = None) -> Response:
        o = self.get_object()
        return self.run(
            o,
            code="purchasing.approve",
            warehouse=o.warehouse,
            event="rejected",
            step=lambda: services.decide_order(o, user=request.user, approve=False),
        )

    @extend_schema(request=None, responses=PurchaseOrderSerializer)
    @action(detail=True, methods=["post"])
    def cancel(self, request: Request, pk: Any = None) -> Response:
        o = self.get_object()
        return self.run(
            o,
            code="purchasing.create",
            warehouse=o.warehouse,
            event="cancelled",
            step=lambda: services.cancel_order(o, user=request.user),
        )

    @extend_schema(request=None, responses=PurchaseOrderSerializer)
    @action(detail=True, methods=["post"])
    def close(self, request: Request, pk: Any = None) -> Response:
        o = self.get_object()
        return self.run(
            o,
            code="purchasing.approve",
            warehouse=o.warehouse,
            event="closed",
            step=lambda: services.close_order(o, user=request.user),
        )

    @extend_schema(request=ReceiveSerializer, responses=PurchaseOrderSerializer)
    @action(detail=True, methods=["post"])
    def receive(self, request: Request, pk: Any = None) -> Response:
        """Record a delivery (a goods receipt). Partial deliveries are fine."""
        o = self.get_object()
        body = ReceiveSerializer(data=request.data, context={"request": request})
        body.is_valid(raise_exception=True)
        data = body.validated_data
        self.check_warehouse("purchasing.receive", o.warehouse)
        receipt = services.receive_goods(
            o, user=request.user, location=data.get("location"), freight=data["freight"],
            delivery_note=data.get("delivery_note", ""), note=data.get("note", ""),
            lines=[services.ReceiptLineInput(
                ln["line"], ln["quantity"], ln["rejected_quantity"],
                ln.get("rejection_reason", ""), ln.get("lot_number", ""),
                ln.get("expiry_date"), ln.get("serials", []),
            ) for ln in data["lines"]],
        )  # fmt: skip
        record_event("goods_receipt.created", actor=request.user, entity=receipt,
                     branch_id=o.warehouse.branch_id, request=request,
                     metadata={"order": o.number, "receipt": receipt.number})  # fmt: skip
        return Response(self.get_serializer(self.get_queryset().get(pk=o.pk)).data)


# --- Goods receipts (read-only; created by receiving an order) ------------------------


class ReceiptLineSerializer(CostHidingMixin, ItemFields, serializers.Serializer[Any]):
    id = serializers.UUIDField(read_only=True)
    variant = serializers.UUIDField(source="order_line.variant_id", read_only=True)
    sku = serializers.CharField(source="order_line.variant.sku", read_only=True)
    item_name = serializers.CharField(source="order_line.variant.product.name", read_only=True)
    unit = serializers.CharField(source="order_line.variant.product.base_unit.code",
                                 read_only=True)  # fmt: skip
    tracking = serializers.CharField(source="order_line.variant.product.tracking", read_only=True)
    order_line = serializers.UUIDField(source="order_line_id", read_only=True)
    order_unit_code = serializers.CharField(source="order_line.unit.code", read_only=True)
    quantity = qty_field(read_only=True)
    rejected_quantity = qty_field(read_only=True)
    rejection_reason = serializers.CharField(read_only=True)
    lot_number = serializers.CharField(source="lot.lot_number", read_only=True, default=None)
    serials = serializers.ListField(child=serializers.CharField(), read_only=True)
    base_quantity = qty_field(read_only=True)
    landed_unit_cost = price_field(read_only=True)
    value = price_field(read_only=True)


class GoodsReceiptSerializer(CostHidingMixin, serializers.ModelSerializer[GoodsReceipt]):
    order_number = serializers.CharField(source="purchase_order.number", read_only=True)
    supplier_name = serializers.CharField(source="purchase_order.supplier.name", read_only=True)
    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True)
    location_code = serializers.CharField(source="location.code", read_only=True)
    received_by_name = serializers.SerializerMethodField()
    lines = ReceiptLineSerializer(many=True, read_only=True)

    class Meta:
        model = GoodsReceipt
        fields = ["id", "number", "purchase_order", "order_number", "supplier_name", "warehouse",
                  "warehouse_code", "location", "location_code", "delivery_note", "freight",
                  "note", "received_by_name", "received_at", "lines"]  # fmt: skip
        read_only_fields = fields

    def get_received_by_name(self, obj: GoodsReceipt) -> str | None:
        return _name(obj.received_by)


@extend_schema(parameters=DOC_PARAMS)
class GoodsReceiptViewSet(WarehouseDocumentViewSet):
    queryset = GoodsReceipt.objects.none()
    serializer_class = GoodsReceiptSerializer
    view_permission = "purchasing.view"
    status_filter = False
    action_permissions = {"list": "purchasing.view", "retrieve": "purchasing.view"}

    def select_related_fields(self) -> list[str]:
        return ["warehouse", "location", "received_by", "purchase_order__supplier"]

    def get_queryset(self) -> QuerySet[Any]:
        qs = super().get_queryset().prefetch_related(
            "lines__order_line__variant__product__base_unit", "lines__order_line__unit",
            "lines__lot",
        )  # fmt: skip
        order = uuid_param(self.request, "purchase_order")
        return qs.filter(purchase_order_id=order) if order else qs


# --- Supplier invoices ---------------------------------------------------------------


class InvoiceLineSerializer(ItemFields, serializers.Serializer[Any]):
    id = serializers.UUIDField(read_only=True)
    order_line = serializers.UUIDField(source="order_line_id", read_only=True)
    variant = serializers.UUIDField(source="order_line.variant_id", read_only=True)
    sku = serializers.CharField(source="order_line.variant.sku", read_only=True)
    item_name = serializers.CharField(source="order_line.variant.product.name", read_only=True)
    unit = serializers.CharField(source="order_line.unit.code", read_only=True)
    tracking = serializers.CharField(source="order_line.variant.product.tracking", read_only=True)
    quantity = qty_field(read_only=True)
    unit_price = price_field(read_only=True)


class SupplierInvoiceSerializer(serializers.ModelSerializer[SupplierInvoice]):
    supplier_name = serializers.CharField(source="supplier.name", read_only=True)
    order_number = serializers.CharField(source="purchase_order.number", read_only=True)
    currency = serializers.CharField(source="purchase_order.currency", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    created_by_name = serializers.SerializerMethodField()
    accepted_by_name = serializers.SerializerMethodField()
    lines = InvoiceLineSerializer(many=True, read_only=True)

    class Meta:
        model = SupplierInvoice
        fields = ["id", "number", "supplier", "supplier_name", "purchase_order", "order_number",
                  "supplier_invoice_number", "invoice_date", "due_date", "status",
                  "status_label", "currency", "total", "mismatches", "note", "created_by_name",
                  "accepted_by_name", "created_at", "lines"]  # fmt: skip
        read_only_fields = fields

    def get_created_by_name(self, obj: SupplierInvoice) -> str | None:
        return _name(obj.created_by)

    def get_accepted_by_name(self, obj: SupplierInvoice) -> str | None:
        return _name(obj.accepted_by)


class InvoiceLineInput(serializers.Serializer[Any]):
    line = serializers.UUIDField()
    quantity = qty_field()
    unit_price = price_field()


class InvoiceCreateSerializer(serializers.Serializer[Any]):
    purchase_order = OrganizationScopedPKField(queryset=PurchaseOrder.objects.all())
    supplier_invoice_number = serializers.CharField(max_length=60)
    invoice_date = serializers.DateField()
    due_date = serializers.DateField(required=False, allow_null=True)
    note = serializers.CharField(required=False, allow_blank=True, max_length=255)
    lines = LineListField(child=InvoiceLineInput())


@extend_schema(parameters=DOC_PARAMS)
class SupplierInvoiceViewSet(WarehouseDocumentViewSet):
    queryset = SupplierInvoice.objects.none()
    serializer_class = SupplierInvoiceSerializer
    view_permission = "purchasing.view"
    warehouse_fields = ("purchase_order__warehouse",)
    audit_prefix = "supplier_invoice"
    action_permissions = {
        "list": "purchasing.view", "retrieve": "purchasing.view",
        "create": "purchasing.invoice", "accept": "purchasing.approve",
        "cancel": "purchasing.invoice",
    }  # fmt: skip

    def select_related_fields(self) -> list[str]:
        return ["supplier", "purchase_order__warehouse", "created_by", "accepted_by"]

    def filter_list(self, qs: QuerySet[Any]) -> QuerySet[Any]:
        qs = super().filter_list(qs)
        order = uuid_param(self.request, "purchase_order")
        return qs.filter(purchase_order_id=order) if order else qs

    def get_queryset(self) -> QuerySet[Any]:
        return (
            super()
            .get_queryset()
            .prefetch_related(
                "lines__order_line__variant__product__base_unit", "lines__order_line__unit"
            )
        )

    @extend_schema(request=InvoiceCreateSerializer, responses=SupplierInvoiceSerializer)
    def create(self, request: Request) -> Response:
        body = InvoiceCreateSerializer(data=request.data, context={"request": request})
        body.is_valid(raise_exception=True)
        data = body.validated_data
        order = data["purchase_order"]
        self.check_warehouse("purchasing.invoice", order.warehouse)
        invoice = services.record_invoice(
            order, supplier_invoice_number=data["supplier_invoice_number"],
            invoice_date=data["invoice_date"], due_date=data.get("due_date"),
            note=data.get("note", ""), user=request.user,
            lines=[services.InvoiceLineInput(ln["line"], ln["quantity"], ln["unit_price"])
                   for ln in data["lines"]],
        )  # fmt: skip
        self.audit_created(invoice, order.warehouse,
                           {"status": invoice.status, "total": str(invoice.total)})  # fmt: skip
        return Response(self.get_serializer(self.get_queryset().get(pk=invoice.pk)).data,
                        status=201)  # fmt: skip

    @extend_schema(request=None, responses=SupplierInvoiceSerializer)
    @action(detail=True, methods=["post"])
    def accept(self, request: Request, pk: Any = None) -> Response:
        inv = self.get_object()
        return self.run(
            inv,
            code="purchasing.approve",
            warehouse=inv.purchase_order.warehouse,
            event="accepted",
            step=lambda: services.accept_invoice(inv, user=request.user),
        )

    @extend_schema(request=None, responses=SupplierInvoiceSerializer)
    @action(detail=True, methods=["post"])
    def cancel(self, request: Request, pk: Any = None) -> Response:
        inv = self.get_object()
        return self.run(
            inv,
            code="purchasing.invoice",
            warehouse=inv.purchase_order.warehouse,
            event="cancelled",
            step=lambda: services.cancel_invoice(inv, user=request.user),
        )


# --- Supplier returns ----------------------------------------------------------------


class ReturnLineSerializer(CostHidingMixin, ItemFields, serializers.Serializer[Any]):
    id = serializers.UUIDField(read_only=True)
    variant = serializers.UUIDField(source="variant_id", read_only=True)
    location_code = serializers.CharField(source="location.code", read_only=True)
    lot_number = serializers.CharField(source="lot.lot_number", read_only=True, default=None)
    quantity = qty_field(read_only=True)
    serials = serializers.ListField(child=serializers.CharField(), read_only=True)
    unit_cost = price_field(read_only=True)
    value = price_field(read_only=True)


class SupplierReturnSerializer(serializers.ModelSerializer[SupplierReturn]):
    supplier_name = serializers.CharField(source="supplier.name", read_only=True)
    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True)
    order_number = serializers.CharField(source="purchase_order.number", read_only=True,
                                         default=None)  # fmt: skip
    created_by_name = serializers.SerializerMethodField()
    lines = ReturnLineSerializer(many=True, read_only=True)

    class Meta:
        model = SupplierReturn
        fields = ["id", "number", "supplier", "supplier_name", "warehouse", "warehouse_code",
                  "purchase_order", "order_number", "reason", "created_by_name", "created_at",
                  "lines"]  # fmt: skip
        read_only_fields = fields

    def get_created_by_name(self, obj: SupplierReturn) -> str | None:
        return _name(obj.created_by)


class ReturnLineInput(serializers.Serializer[Any]):
    variant = variant_field()
    quantity = qty_field()
    location = location_field(required=False, allow_null=True)
    lot_number = serializers.CharField(required=False, allow_blank=True, max_length=60)
    serials = serializers.ListField(child=serializers.CharField(max_length=80), required=False)


class ReturnCreateSerializer(serializers.Serializer[Any]):
    supplier = OrganizationScopedPKField(queryset=Supplier.objects.all())
    warehouse = OrganizationScopedPKField(queryset=Warehouse.objects.all())
    purchase_order = OrganizationScopedPKField(queryset=PurchaseOrder.objects.all(),
                                               required=False, allow_null=True)  # fmt: skip
    reason = serializers.CharField(max_length=255)
    lines = LineListField(child=ReturnLineInput())


@extend_schema(parameters=DOC_PARAMS)
class SupplierReturnViewSet(WarehouseDocumentViewSet):
    queryset = SupplierReturn.objects.none()
    serializer_class = SupplierReturnSerializer
    view_permission = "purchasing.view"
    status_filter = False
    audit_prefix = "supplier_return"
    action_permissions = {"list": "purchasing.view", "retrieve": "purchasing.view",
                          "create": "purchasing.return"}  # fmt: skip

    def select_related_fields(self) -> list[str]:
        return [*super().select_related_fields(), "supplier", "purchase_order"]

    def get_queryset(self) -> QuerySet[Any]:
        return (
            super()
            .get_queryset()
            .prefetch_related("lines__variant__product__base_unit", "lines__location", "lines__lot")
        )

    @extend_schema(request=ReturnCreateSerializer, responses=SupplierReturnSerializer)
    def create(self, request: Request) -> Response:
        body = ReturnCreateSerializer(data=request.data, context={"request": request})
        body.is_valid(raise_exception=True)
        data = body.validated_data
        self.check_warehouse("purchasing.return", data["warehouse"])
        doc = services.return_to_supplier(
            supplier=data["supplier"], warehouse=data["warehouse"], reason=data["reason"],
            purchase_order=data.get("purchase_order"), user=request.user,
            lines=[services.ReturnLineInput(
                ln["variant"], ln["quantity"], ln.get("location"), ln.get("lot_number", ""),
                ln.get("serials", []),
            ) for ln in data["lines"]],
        )  # fmt: skip
        self.audit_created(doc, data["warehouse"], {"lines": len(data["lines"])})
        return Response(self.get_serializer(self.get_queryset().get(pk=doc.pk)).data, status=201)
