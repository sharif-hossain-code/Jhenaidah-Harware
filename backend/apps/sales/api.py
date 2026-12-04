"""Sales API: cart quotes, checkout, suspended sales, voids, receipts and returns.

Lists show only sales of branches where the caller holds ``sales.view``. Selling,
suspending and returning happen on the caller's own open register session.
Discounts, voids and refunds need the permission in the branch, or a manager's
one-time approval token (``apps.pos.approvals``).
"""

from __future__ import annotations

from typing import Any

from django.db.models import Prefetch, Q, QuerySet
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema, inline_serializer
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response

from apps.access.permissions import ActionPermission, current_org_id, require_scope
from apps.access.services import scoped_branches
from apps.audit.services import record_event
from apps.catalog.models import UnitOfMeasure
from apps.core.serializers import OrganizationScopedPKField, uuid_param
from apps.customers.models import Customer
from apps.inventory.api import variant_field
from apps.inventory.api_base import CostHidingMixin, LineListField, price_field, qty_field
from apps.pos import approvals
from apps.pos.api import amount_field
from apps.pos.models import RegisterSession, SessionStatus

from . import services
from .models import (
    PaymentMethod,
    Sale,
    SaleLine,
    SalePayment,
    SaleReturn,
    SaleReturnLine,
    SaleStatus,
)


def _name(user: Any) -> str | None:
    return None if user is None else (user.get_full_name() or user.get_username())


# --- Read serializers --------------------------------------------------------------


class SaleLineSerializer(CostHidingMixin, serializers.ModelSerializer[SaleLine]):
    cost_fields = {"cost_value"}
    sku = serializers.CharField(source="variant.sku", read_only=True)
    item_name = serializers.CharField(source="variant.product.name", read_only=True)
    item_name_ar = serializers.CharField(source="variant.product.name_ar", read_only=True)
    unit_code = serializers.CharField(source="unit.code", read_only=True)
    tracking = serializers.CharField(source="variant.product.tracking", read_only=True)
    barcode = serializers.SerializerMethodField()

    class Meta:
        model = SaleLine
        fields = [
            "id",
            "line_no",
            "variant",
            "sku",
            "barcode",
            "item_name",
            "item_name_ar",
            "unit",
            "unit_code",
            "tracking",
            "quantity",
            "base_quantity",
            "resolved_unit_price",
            "unit_price",
            "discount_amount",
            "line_total",
            "serials",
            "returned_quantity",
            "refunded_amount",
            "cost_value",
        ]
        read_only_fields = fields

    def get_barcode(self, obj: SaleLine) -> str:
        """The code printed on the receipt: the barcode for the unit sold, else the
        item's unit barcode, else its SKU. Uses the prefetched barcodes."""
        codes = list(obj.variant.barcodes.all())
        for unit_id in (obj.unit_id, None):
            for code in codes:
                if code.unit_id == unit_id:
                    return code.code
        return obj.variant.sku


class PaymentSerializer(serializers.ModelSerializer[SalePayment]):
    method_label = serializers.CharField(source="get_method_display", read_only=True)

    class Meta:
        model = SalePayment
        fields = ["id", "method", "method_label", "amount", "tendered", "change", "reference"]
        read_only_fields = fields


class SaleSerializer(serializers.ModelSerializer[Sale]):
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    branch_code = serializers.CharField(source="branch.code", read_only=True)
    branch_name = serializers.CharField(source="branch.name", read_only=True)
    branch_address = serializers.CharField(source="branch.address", read_only=True)
    branch_phone = serializers.CharField(source="branch.phone", read_only=True)
    branch_address_ar = serializers.CharField(source="branch.address_ar", read_only=True)
    branch_email = serializers.CharField(source="branch.email", read_only=True)
    receipt_footer = serializers.CharField(source="branch.receipt_footer", read_only=True)
    receipt_footer_ar = serializers.CharField(source="branch.receipt_footer_ar", read_only=True)
    organization_name = serializers.CharField(source="branch.organization.name", read_only=True)
    organization_name_ar = serializers.CharField(
        source="branch.organization.name_ar", read_only=True
    )
    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True)
    session_number = serializers.CharField(source="session.number", read_only=True, allow_null=True)
    register_code = serializers.CharField(
        source="session.register.code", read_only=True, allow_null=True
    )
    customer_code = serializers.CharField(source="customer.code", read_only=True, allow_null=True)
    refundable = serializers.SerializerMethodField()
    created_by = serializers.SerializerMethodField()
    completed_by = serializers.SerializerMethodField()
    discount_approved_by = serializers.SerializerMethodField()
    voided_by = serializers.SerializerMethodField()
    lines = SaleLineSerializer(many=True, read_only=True)
    payments = PaymentSerializer(many=True, read_only=True)
    returns = serializers.SerializerMethodField()

    class Meta:
        model = Sale
        fields = [
            "id",
            "number",
            "status",
            "status_label",
            "channel",
            "branch",
            "branch_code",
            "branch_name",
            "branch_address",
            "branch_phone",
            "branch_address_ar",
            "branch_email",
            "receipt_footer",
            "receipt_footer_ar",
            "organization_name",
            "organization_name_ar",
            "warehouse",
            "warehouse_code",
            "session",
            "session_number",
            "register_code",
            "customer",
            "customer_code",
            "customer_name",
            "customer_phone",
            "price_type",
            "currency",
            "subtotal",
            "discount_total",
            "total",
            "paid_total",
            "change_given",
            "refunded_total",
            "refundable",
            "note",
            "created_by",
            "created_at",
            "due_date",
            "completed_at",
            "completed_by",
            "discount_approved_by",
            "voided_at",
            "voided_by",
            "void_reason",
            "lines",
            "payments",
            "returns",
        ]
        read_only_fields = fields

    def get_refundable(self, obj: Sale) -> str:
        return str(services.refundable(obj))

    def get_created_by(self, obj: Sale) -> str | None:
        return _name(obj.created_by)

    def get_completed_by(self, obj: Sale) -> str | None:
        return _name(obj.completed_by)

    def get_discount_approved_by(self, obj: Sale) -> str | None:
        return _name(obj.discount_approved_by)

    def get_voided_by(self, obj: Sale) -> str | None:
        return _name(obj.voided_by)

    def get_returns(self, obj: Sale) -> list[dict[str, Any]]:
        return [
            {
                "id": str(r.pk),
                "number": r.number,
                "refund_total": str(r.refund_total),
                "refund_method": r.refund_method,
                "created_at": r.created_at,
            }
            for r in obj.returns.all()
        ]


class SaleListSerializer(serializers.ModelSerializer[Sale]):
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    branch_code = serializers.CharField(source="branch.code", read_only=True)
    register_code = serializers.CharField(
        source="session.register.code", read_only=True, allow_null=True
    )
    created_by = serializers.SerializerMethodField()
    item_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Sale
        fields = [
            "id",
            "number",
            "status",
            "status_label",
            "branch",
            "branch_code",
            "register_code",
            "customer",
            "customer_name",
            "total",
            "discount_total",
            "refunded_total",
            "created_by",
            "created_at",
            "completed_at",
            "item_count",
        ]
        read_only_fields = fields

    def get_created_by(self, obj: Sale) -> str | None:
        return _name(obj.created_by)


# --- Input serializers -------------------------------------------------------------


class LineInputSerializer(serializers.Serializer[Any]):
    variant = variant_field()
    unit = OrganizationScopedPKField(
        queryset=UnitOfMeasure.objects.all(), required=False, allow_null=True
    )
    quantity = qty_field()
    discount_percent = serializers.DecimalField(
        max_digits=5, decimal_places=2, required=False, allow_null=True
    )
    unit_price = price_field(required=False, allow_null=True)
    serials = serializers.ListField(
        child=serializers.CharField(max_length=80), required=False, max_length=500
    )


def _session_field() -> OrganizationScopedPKField:
    return OrganizationScopedPKField(
        queryset=RegisterSession.objects.select_related("branch", "register__warehouse")
    )


def _customer_field() -> OrganizationScopedPKField:
    return OrganizationScopedPKField(
        queryset=Customer.objects.select_related("group"), required=False, allow_null=True
    )


class QuoteInputSerializer(serializers.Serializer[Any]):
    session = _session_field()
    customer = _customer_field()
    lines = LineListField(child=LineInputSerializer(), max_length=200)


class PaymentInputSerializer(serializers.Serializer[Any]):
    method = serializers.ChoiceField(choices=PaymentMethod.choices)
    amount = amount_field()
    tendered = amount_field(required=False, allow_null=True)
    reference = serializers.CharField(required=False, allow_blank=True, max_length=60)


class CheckoutInputSerializer(serializers.Serializer[Any]):
    session = _session_field()
    idempotency_key = serializers.CharField(max_length=64)
    customer = _customer_field()
    customer_name = serializers.CharField(required=False, allow_blank=True, max_length=200)
    customer_phone = serializers.CharField(required=False, allow_blank=True, max_length=30)
    lines = LineListField(child=LineInputSerializer(), max_length=200)
    payments = serializers.ListField(child=PaymentInputSerializer(), max_length=10)
    expected_total = amount_field(required=False, allow_null=True)
    suspended_sale = OrganizationScopedPKField(
        queryset=Sale.objects.all(), required=False, allow_null=True
    )
    approval = serializers.CharField(required=False, allow_blank=True)
    # Going over the customer's credit with an on-account payment (Phase 8).
    credit_override_reason = serializers.CharField(required=False, allow_blank=True, max_length=300)
    credit_approval = serializers.CharField(required=False, allow_blank=True)
    note = serializers.CharField(required=False, allow_blank=True, max_length=300)


class SuspendInputSerializer(serializers.Serializer[Any]):
    session = _session_field()
    customer = _customer_field()
    customer_name = serializers.CharField(required=False, allow_blank=True, max_length=200)
    lines = LineListField(child=LineInputSerializer(), max_length=200)
    note = serializers.CharField(required=False, allow_blank=True, max_length=300)


class VoidInputSerializer(serializers.Serializer[Any]):
    reason = serializers.CharField(max_length=200)
    approval = serializers.CharField(required=False, allow_blank=True)


QuoteSerializer = inline_serializer(
    "SaleQuote",
    {
        "lines": serializers.ListField(child=serializers.DictField()),
        "subtotal": serializers.CharField(),
        "discount_total": serializers.CharField(),
        "total": serializers.CharField(),
        "currency": serializers.CharField(),
        "needs_approval": serializers.BooleanField(),
    },
)


def _lines(data: list[dict[str, Any]]) -> list[services.LineInput]:
    return [
        services.LineInput(
            variant=ln["variant"],
            quantity=ln["quantity"],
            unit=ln.get("unit"),
            discount_percent=ln.get("discount_percent"),
            unit_price=ln.get("unit_price"),
            serials=ln.get("serials", []),
        )
        for ln in data
    ]


def _own_session(request: Request, session: RegisterSession) -> RegisterSession:
    require_scope(request.user, "sales.create", branch=session.branch)
    if session.status != SessionStatus.OPEN:
        raise services.SaleError("This register session is closed.", "session_closed")
    return session


SALE_LIST_PARAMS = [
    OpenApiParameter("branch", OpenApiTypes.UUID),
    OpenApiParameter("session", OpenApiTypes.UUID),
    OpenApiParameter("status", str),
    OpenApiParameter("search", str, description="Invoice number or customer"),
    OpenApiParameter("date_from", OpenApiTypes.DATE),
    OpenApiParameter("date_to", OpenApiTypes.DATE),
]


@extend_schema(parameters=SALE_LIST_PARAMS)
class SaleViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet[Sale]):
    permission_classes = [IsAuthenticated, ActionPermission]
    action_permissions = {
        "list": "sales.view",
        "retrieve": "sales.view",
        "quote": "sales.create",
        "checkout": "sales.create",
        "suspend": "sales.create",
        "suspended": "sales.create",
        "void": "sales.create",
    }
    serializer_class = SaleSerializer
    queryset = Sale.objects.none()

    def get_serializer_class(self) -> Any:
        return SaleListSerializer if self.action == "list" else SaleSerializer

    def get_queryset(self) -> QuerySet[Sale]:
        user = self.request.user
        code = "sales.create" if self.action in ("void", "suspended") else "sales.view"
        qs = Sale.objects.filter(
            organization_id=current_org_id(self.request),
            branch_id__in=scoped_branches(user, code).values("id"),
        ).select_related(
            "branch__organization",
            "warehouse",
            "session__register",
            "customer",
            "created_by",
            "completed_by",
            "discount_approved_by",
            "voided_by",
        )
        if self.action == "list":
            return self._filter(qs)
        return qs.prefetch_related(
            Prefetch(
                "lines",
                SaleLine.objects.select_related("variant__product", "unit").prefetch_related(
                    "variant__barcodes"
                ),
            ),
            "payments",
            "returns",
        )

    def _filter(self, qs: QuerySet[Sale]) -> QuerySet[Sale]:
        from django.db.models import Count

        params = self.request.query_params
        for name in ("branch", "session"):
            value = uuid_param(self.request, name)
            if value:
                qs = qs.filter(**{f"{name}_id": value})
        status = params.get("status")
        qs = (
            qs.filter(status__in=status.split(","))
            if status
            else qs.exclude(status=SaleStatus.SUSPENDED)
        )
        search = (params.get("search") or "").strip()
        if search:
            qs = qs.filter(
                Q(number__icontains=search)
                | Q(customer_name__icontains=search)
                | Q(customer_phone__icontains=search)
            )
        if params.get("date_from"):
            qs = qs.filter(created_at__date__gte=params["date_from"])
        if params.get("date_to"):
            qs = qs.filter(created_at__date__lte=params["date_to"])
        return qs.annotate(item_count=Count("lines")).order_by("-created_at")

    def _audit(self, sale: Sale, event: str, metadata: dict[str, Any]) -> None:
        record_event(
            f"sale.{event}",
            actor=self.request.user,
            entity=sale,
            branch_id=sale.branch_id,
            request=self.request,
            metadata=metadata,
        )

    def _fresh(self, sale: Sale) -> dict[str, Any]:
        obj = (
            Sale.objects.select_related(
                "branch__organization",
                "warehouse",
                "session__register",
                "customer",
                "created_by",
                "completed_by",
                "discount_approved_by",
                "voided_by",
            )
            .prefetch_related(
                Prefetch(
                    "lines",
                    SaleLine.objects.select_related("variant__product", "unit").prefetch_related(
                        "variant__barcodes"
                    ),
                ),
                "payments",
                "returns",
            )
            .get(pk=sale.pk)
        )
        return SaleSerializer(obj, context={"request": self.request}).data

    @extend_schema(request=QuoteInputSerializer, responses=QuoteSerializer)
    @action(detail=False, methods=["post"])
    def quote(self, request: Request) -> Response:
        """Price a cart. Lines whose discount needs a manager are flagged, not refused."""
        body = QuoteInputSerializer(data=request.data, context={"request": request})
        body.is_valid(raise_exception=True)
        data = body.validated_data
        session = _own_session(request, data["session"])
        priced, totals = services.quote(
            branch=session.branch,
            customer=data.get("customer"),
            lines=_lines(data["lines"]),
            user=request.user,
        )
        return Response(
            {
                "lines": [
                    {
                        "variant": str(p.input.variant.pk),
                        "sku": p.quote.sku,
                        "item_name": p.quote.product_name,
                        "unit": p.quote.unit_id,
                        "unit_code": p.quote.unit_code,
                        "quantity": str(p.quote.quantity),
                        "resolved_unit_price": str(p.quote.resolved_unit_price),
                        "unit_price": str(p.quote.unit_price),
                        "discount_amount": str(p.discount_amount),
                        "line_total": str(p.quote.line_total),
                        "source": p.quote.source,
                        "needs_approval": p.needs_approval,
                    }
                    for p in priced
                ],
                "subtotal": str(totals.subtotal),
                "discount_total": str(totals.discount_total),
                "total": str(totals.total),
                "currency": priced[0].quote.currency,
                "needs_approval": any(p.needs_approval for p in priced),
            }
        )

    @extend_schema(
        request=CheckoutInputSerializer, responses={200: SaleSerializer, 201: SaleSerializer}
    )
    @action(detail=False, methods=["post"])
    def checkout(self, request: Request) -> Response:
        """Complete a sale. Repeating a request with the same ``idempotency_key`` returns
        the first sale (200) and changes nothing."""
        body = CheckoutInputSerializer(data=request.data, context={"request": request})
        body.is_valid(raise_exception=True)
        data = body.validated_data
        session = _own_session(request, data["session"])
        approver = None
        # A retried request is answered from the first sale, before any approval is used.
        replay = Sale.objects.filter(
            organization_id=session.organization_id, idempotency_key=data["idempotency_key"]
        ).exists()
        if data.get("approval") and not replay:
            approver = approvals.use_token(
                request.user, "sales.discount", session.branch, data["approval"]
            )
        credit_approver = None
        if data.get("credit_approval") and not replay:
            credit_approver = approvals.use_token(
                request.user, "customers.credit_override", session.branch,
                data["credit_approval"],
            )  # fmt: skip
        suspended = data.get("suspended_sale")
        sale, created = services.checkout(
            session=session,
            user=request.user,
            lines=_lines(data["lines"]),
            payments=[
                services.PaymentInput(
                    p["method"], p["amount"], p.get("tendered"), p.get("reference", "")
                )
                for p in data["payments"]
            ],
            idempotency_key=data["idempotency_key"],
            customer=data.get("customer"),
            customer_name=data.get("customer_name", ""),
            customer_phone=data.get("customer_phone", ""),
            expected_total=data.get("expected_total"),
            suspended_sale=suspended,
            discount_approver=approver,
            credit_approver=credit_approver,
            credit_override_reason=data.get("credit_override_reason", ""),
            note=data.get("note", ""),
            request=request,
        )
        if created:
            self._audit(
                sale,
                "completed",
                {
                    "total": str(sale.total),
                    "discount_total": str(sale.discount_total),
                    "payments": [p["method"] for p in data["payments"]],
                    "discount_approved_by": approver.get_username() if approver else None,
                    "resumed": bool(suspended),
                },
            )
        return Response(self._fresh(sale), status=201 if created else 200)

    @extend_schema(request=SuspendInputSerializer, responses={201: SaleSerializer})
    @action(detail=False, methods=["post"])
    def suspend(self, request: Request) -> Response:
        body = SuspendInputSerializer(data=request.data, context={"request": request})
        body.is_valid(raise_exception=True)
        data = body.validated_data
        session = _own_session(request, data["session"])
        sale = services.suspend(
            session=session,
            user=request.user,
            lines=_lines(data["lines"]),
            customer=data.get("customer"),
            customer_name=data.get("customer_name", ""),
            note=data.get("note", ""),
        )
        self._audit(sale, "suspended", {"total": str(sale.total)})
        return Response(self._fresh(sale), status=201)

    @extend_schema(
        responses=SaleSerializer(many=True),
        parameters=[OpenApiParameter("branch", OpenApiTypes.UUID)],
    )
    @action(detail=False, methods=["get"], pagination_class=None)
    def suspended(self, request: Request) -> Response:
        """Parked carts in branches where the caller can sell."""
        qs = self.get_queryset().filter(status=SaleStatus.SUSPENDED).order_by("created_at")
        branch = uuid_param(request, "branch")
        if branch:
            qs = qs.filter(branch_id=branch)
        return Response(SaleSerializer(qs[:100], many=True, context={"request": request}).data)

    @extend_schema(request=VoidInputSerializer, responses=SaleSerializer)
    @action(detail=True, methods=["post"])
    def void(self, request: Request, pk: Any = None) -> Response:
        """Cancel a suspended sale (needs ``sales.cancel`` or a manager's approval)."""
        sale = self.get_object()
        body = VoidInputSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        approver = approvals.authorizer(
            request.user, "sales.cancel", sale.branch, body.validated_data.get("approval")
        )
        sale = services.void_suspended(
            sale=sale, user=request.user, reason=body.validated_data["reason"]
        )
        self._audit(
            sale, "voided", {"reason": sale.void_reason, "approved_by": approver.get_username()}
        )
        return Response(self._fresh(sale))


# --- Returns -----------------------------------------------------------------------


class SaleReturnLineSerializer(serializers.ModelSerializer[SaleReturnLine]):
    sku = serializers.CharField(source="sale_line.variant.sku", read_only=True)
    item_name = serializers.CharField(source="sale_line.variant.product.name", read_only=True)
    unit_code = serializers.CharField(source="sale_line.unit.code", read_only=True)
    disposition_label = serializers.CharField(source="get_disposition_display", read_only=True)
    disposition_by = serializers.SerializerMethodField()

    class Meta:
        model = SaleReturnLine
        fields = [
            "id",
            "sale_line",
            "sku",
            "item_name",
            "unit_code",
            "quantity",
            "amount",
            "serials",
            "disposition",
            "disposition_label",
            "disposition_by",
            "disposition_at",
        ]
        read_only_fields = fields

    def get_disposition_by(self, obj: SaleReturnLine) -> str | None:
        return _name(obj.disposition_by)


class SaleReturnSerializer(serializers.ModelSerializer[SaleReturn]):
    sale_number = serializers.CharField(source="sale.number", read_only=True)
    branch_code = serializers.CharField(source="branch.code", read_only=True)
    branch_name = serializers.CharField(source="branch.name", read_only=True)
    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True)
    customer_name = serializers.CharField(source="sale.customer_name", read_only=True)
    refund_method_label = serializers.CharField(source="get_refund_method_display", read_only=True)
    created_by = serializers.SerializerMethodField()
    approved_by = serializers.SerializerMethodField()
    lines = SaleReturnLineSerializer(many=True, read_only=True)

    class Meta:
        model = SaleReturn
        fields = [
            "id",
            "number",
            "sale",
            "sale_number",
            "branch",
            "branch_code",
            "branch_name",
            "warehouse",
            "warehouse_code",
            "customer_name",
            "reason",
            "refund_method",
            "refund_method_label",
            "refund_reference",
            "refund_total",
            "created_by",
            "approved_by",
            "created_at",
            "lines",
        ]
        read_only_fields = fields

    def get_created_by(self, obj: SaleReturn) -> str | None:
        return _name(obj.created_by)

    def get_approved_by(self, obj: SaleReturn) -> str | None:
        return _name(obj.approved_by)


class SaleReturnLineInputSerializer(serializers.Serializer[Any]):
    sale_line = serializers.UUIDField()
    quantity = qty_field()
    serials = serializers.ListField(
        child=serializers.CharField(max_length=80), required=False, max_length=500
    )


class ReturnInputSerializer(serializers.Serializer[Any]):
    session = _session_field()
    sale = OrganizationScopedPKField(queryset=Sale.objects.select_related("branch"))
    idempotency_key = serializers.CharField(max_length=64)
    lines = LineListField(child=SaleReturnLineInputSerializer(), max_length=200)
    reason = serializers.CharField(max_length=200)
    refund_method = serializers.ChoiceField(choices=PaymentMethod.choices)
    refund_reference = serializers.CharField(required=False, allow_blank=True, max_length=60)
    approval = serializers.CharField(required=False, allow_blank=True)


class DispositionInputSerializer(serializers.Serializer[Any]):
    line = serializers.UUIDField()
    disposition = serializers.ChoiceField(choices=["restocked", "damaged"])


@extend_schema(
    parameters=[
        OpenApiParameter("branch", OpenApiTypes.UUID),
        OpenApiParameter("sale", OpenApiTypes.UUID),
        OpenApiParameter("search", str),
        OpenApiParameter("pending", bool),
    ]
)
class SaleReturnViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet[SaleReturn]
):
    permission_classes = [IsAuthenticated, ActionPermission]
    action_permissions = {
        "list": "sales.view",
        "retrieve": "sales.view",
        "create": "sales.create",
        "disposition": "inventory.approve",
    }
    serializer_class = SaleReturnSerializer
    queryset = SaleReturn.objects.none()

    def get_queryset(self) -> QuerySet[SaleReturn]:
        user = self.request.user
        if self.action == "disposition":
            qs = SaleReturn.objects.filter(
                warehouse_id__in=_scoped_warehouses(user, "inventory.approve")
            )
        else:
            qs = SaleReturn.objects.filter(
                branch_id__in=scoped_branches(user, "sales.view").values("id")
            )
        qs = (
            qs.filter(organization_id=current_org_id(self.request))
            .select_related(
                "sale",
                "branch",
                "warehouse",
                "created_by",
                "approved_by",
            )
            .prefetch_related(
                Prefetch(
                    "lines",
                    SaleReturnLine.objects.select_related(
                        "sale_line__variant__product", "sale_line__unit", "disposition_by"
                    ),
                )
            )
        )
        if self.action == "list":
            for name in ("branch", "sale"):
                value = uuid_param(self.request, name)
                if value:
                    qs = qs.filter(**{f"{name}_id": value})
            search = (self.request.query_params.get("search") or "").strip()
            if search:
                qs = qs.filter(Q(number__icontains=search) | Q(sale__number__icontains=search))
            if self.request.query_params.get("pending") == "true":
                qs = qs.filter(lines__disposition="pending").distinct()
        return qs

    @extend_schema(
        request=ReturnInputSerializer,
        responses={200: SaleReturnSerializer, 201: SaleReturnSerializer},
    )
    def create(self, request: Request) -> Response:
        """Take goods back into quarantine and refund them (needs ``sales.refund`` or a
        manager's approval). Repeating the same ``idempotency_key`` changes nothing."""
        body = ReturnInputSerializer(data=request.data, context={"request": request})
        body.is_valid(raise_exception=True)
        data = body.validated_data
        session = _own_session(request, data["session"])
        sale = data["sale"]
        if sale.branch_id != session.branch_id:
            raise services.SaleError("Return goods at the branch that sold them.", "wrong_branch")
        replay = SaleReturn.objects.filter(
            organization_id=session.organization_id, idempotency_key=data["idempotency_key"]
        ).exists()
        approver = (
            request.user
            if replay
            else approvals.authorizer(
                request.user, "sales.refund", session.branch, data.get("approval")
            )
        )
        by_id = {ln.pk: ln for ln in sale.lines.select_related("variant__product")}
        items = []
        for ln in data["lines"]:
            line = by_id.get(ln["sale_line"])
            if line is None:
                raise services.SaleError(
                    "A returned line does not belong to this sale.", "invalid_line"
                )
            items.append(services.ReturnLineInput(line, ln["quantity"], ln.get("serials", [])))
        ret, created = services.create_return(
            session=session,
            sale=sale,
            user=request.user,
            approver=approver,
            lines=items,
            reason=data["reason"],
            refund_method=data["refund_method"],
            refund_reference=data.get("refund_reference", ""),
            idempotency_key=data["idempotency_key"],
        )
        if created:
            record_event(
                "sale_return.created",
                actor=request.user,
                entity=ret,
                branch_id=ret.branch_id,
                request=request,
                metadata={
                    "sale": sale.number,
                    "refund_total": str(ret.refund_total),
                    "refund_method": ret.refund_method,
                    "approved_by": approver.get_username(),
                },
            )
        fresh = SaleReturn.objects.select_related(
            "sale", "branch", "warehouse", "created_by", "approved_by"
        ).get(pk=ret.pk)
        return Response(SaleReturnSerializer(fresh).data, status=201 if created else 200)

    @extend_schema(request=DispositionInputSerializer, responses=SaleReturnSerializer)
    @action(detail=True, methods=["post"])
    def disposition(self, request: Request, pk: Any = None) -> Response:
        """After inspection: put the goods back into sellable stock, or mark them damaged."""
        ret = self.get_object()
        body = DispositionInputSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        line = ret.lines.filter(pk=body.validated_data["line"]).first()
        if line is None:
            raise services.SaleError("That line is not part of this return.", "invalid_line")
        require_scope(request.user, "inventory.approve", warehouse=ret.warehouse)
        services.set_disposition(
            line=line, user=request.user, disposition=body.validated_data["disposition"]
        )
        record_event(
            "sale_return.disposition",
            actor=request.user,
            entity=ret,
            branch_id=ret.branch_id,
            request=request,
            metadata={
                "line": str(line.pk),
                "sku": line.sale_line.variant.sku,
                "disposition": body.validated_data["disposition"],
            },
        )
        return Response(SaleReturnSerializer(self.get_queryset().get(pk=ret.pk)).data)


def _scoped_warehouses(user: Any, code: str) -> Any:
    from apps.access.services import scoped_warehouses

    return scoped_warehouses(user, code).values("id")
