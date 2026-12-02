"""Quotations, sales orders and customer invoices (Phase 8). Documents are scoped to
the branches where the caller holds the permission."""

from __future__ import annotations

from typing import Any

from django.db.models import Q, QuerySet
from django.http import HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response

from apps.access.permissions import ActionPermission, current_org_id, require_scope
from apps.access.services import scoped_branches
from apps.core.serializers import OrganizationScopedPKField, uuid_param
from apps.customers.models import Customer, CustomerAddress, CustomerContact
from apps.organizations.models import Branch, Warehouse
from apps.sales.api import LineInputSerializer
from apps.sales.services import LineInput

from . import credit, services
from .models import (
    Quotation,
    QuotationLine,
    SalesCreditNote,
    SalesCreditNoteLine,
    SalesInvoice,
    SalesInvoiceLine,
    SalesOrder,
    SalesOrderLine,
)


def _name(user: Any) -> str:
    return (user.get_full_name() or user.get_username()) if user else ""


# --- Read serializers --------------------------------------------------------------

LINE_FIELDS = [
    "id", "line_no", "variant", "sku", "description", "unit", "unit_code", "quantity",
    "factor", "base_quantity", "resolved_unit_price", "unit_price", "line_total",
    "discount_percent", "price_source", "price_list_code",
]  # fmt: skip


class _LineMixin(serializers.Serializer[Any]):
    sku = serializers.CharField(source="variant.sku", read_only=True)
    unit_code = serializers.CharField(source="unit.code", read_only=True)
    discount_percent = serializers.SerializerMethodField()
    price_source = serializers.SerializerMethodField()
    price_list_code = serializers.SerializerMethodField()

    def get_discount_percent(self, obj: Any) -> str:
        if not obj.resolved_unit_price or obj.unit_price >= obj.resolved_unit_price:
            return "0.00"
        pct = (obj.resolved_unit_price - obj.unit_price) * 100 / obj.resolved_unit_price
        return f"{pct:.2f}"

    def get_price_source(self, obj: Any) -> str:
        return str(obj.price_snapshot.get("source", ""))

    def get_price_list_code(self, obj: Any) -> str:
        return str(obj.price_snapshot.get("price_list_code") or "")


class QuotationLineSerializer(_LineMixin, serializers.ModelSerializer[QuotationLine]):
    class Meta:
        model = QuotationLine
        fields = [*LINE_FIELDS, "needs_approval", "price_snapshot"]
        read_only_fields = fields


class SalesOrderLineSerializer(_LineMixin, serializers.ModelSerializer[SalesOrderLine]):
    remaining_quantity = serializers.SerializerMethodField()

    class Meta:
        model = SalesOrderLine
        fields = [*LINE_FIELDS, "invoiced_quantity", "invoiced_amount", "remaining_quantity",
                  "allocations", "price_snapshot"]  # fmt: skip
        read_only_fields = fields

    def get_remaining_quantity(self, obj: SalesOrderLine) -> str:
        return str(obj.quantity - obj.invoiced_quantity)


HEADER_FIELDS = [
    "id", "number", "status", "status_label", "branch", "branch_code", "warehouse",
    "warehouse_code", "customer", "customer_code", "customer_name", "contact", "contact_name",
    "address", "address_text", "project_name", "customer_reference", "payment_terms_days",
    "terms", "note", "currency", "subtotal", "discount_total", "total", "created_by_name",
    "created_at",
]  # fmt: skip


class _HeaderMixin(serializers.Serializer[Any]):
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    branch_code = serializers.CharField(source="branch.code", read_only=True)
    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True)
    customer_code = serializers.CharField(source="customer.code", read_only=True)
    contact_name = serializers.CharField(source="contact.name", read_only=True, default="")
    created_by_name = serializers.SerializerMethodField()

    def get_created_by_name(self, obj: Any) -> str:
        return _name(obj.created_by)


class QuotationSerializer(_HeaderMixin, serializers.ModelSerializer[Quotation]):
    lines = QuotationLineSerializer(many=True, read_only=True)
    is_expired = serializers.SerializerMethodField()
    approved_by_name = serializers.SerializerMethodField()
    sales_order = serializers.SerializerMethodField()
    sales_order_number = serializers.SerializerMethodField()

    class Meta:
        model = Quotation
        fields = [
            *HEADER_FIELDS, "valid_until", "is_expired", "needs_approval", "submitted_at",
            "approved_at", "approved_by_name", "approval_note", "rejected_reason",
            "accepted_at", "cancelled_reason", "sales_order", "sales_order_number", "lines",
        ]  # fmt: skip
        read_only_fields = fields

    def get_is_expired(self, obj: Quotation) -> bool:
        from apps.accounting.posting import business_today

        return obj.status in ("draft", "pending_approval", "approved") and (
            obj.valid_until < business_today()
        )

    def get_approved_by_name(self, obj: Quotation) -> str:
        return _name(obj.approved_by)

    def _order(self, obj: Quotation) -> SalesOrder | None:
        return getattr(obj, "sales_order", None)

    def get_sales_order(self, obj: Quotation) -> str | None:
        order = self._order(obj)
        return str(order.pk) if order else None

    def get_sales_order_number(self, obj: Quotation) -> str:
        order = self._order(obj)
        return order.number if order else ""


class QuotationListSerializer(QuotationSerializer):
    class Meta(QuotationSerializer.Meta):
        fields = [f for f in QuotationSerializer.Meta.fields if f != "lines"]
        read_only_fields = fields


class SalesInvoiceLineSerializer(serializers.ModelSerializer[SalesInvoiceLine]):
    line_no = serializers.IntegerField(source="order_line.line_no", read_only=True)
    description = serializers.CharField(source="order_line.description", read_only=True)
    unit_code = serializers.CharField(source="order_line.unit.code", read_only=True)

    class Meta:
        model = SalesInvoiceLine
        fields = ["id", "line_no", "description", "sku", "unit_code", "quantity",
                  "base_quantity", "unit_price", "resolved_amount", "line_total",
                  "credited_quantity", "credited_amount"]  # fmt: skip
        read_only_fields = fields

    sku = serializers.CharField(source="order_line.variant.sku", read_only=True)


class CreditNoteLineSerializer(serializers.ModelSerializer[SalesCreditNoteLine]):
    description = serializers.CharField(source="invoice_line.order_line.description",
                                        read_only=True)  # fmt: skip
    disposition_label = serializers.CharField(source="get_disposition_display", read_only=True)
    disposition_by = serializers.SerializerMethodField()

    class Meta:
        model = SalesCreditNoteLine
        fields = ["id", "invoice_line", "description", "quantity", "amount", "restocked",
                  "disposition", "disposition_label", "disposition_by",
                  "disposition_at"]  # fmt: skip
        read_only_fields = fields

    def get_disposition_by(self, obj: SalesCreditNoteLine) -> str | None:
        user = obj.disposition_by
        return (user.get_full_name() or user.username) if user else None


class CreditNoteSerializer(serializers.ModelSerializer[SalesCreditNote]):
    invoice_number = serializers.CharField(source="invoice.number", read_only=True)
    customer_name = serializers.CharField(source="customer.name", read_only=True)
    created_by_name = serializers.SerializerMethodField()
    lines = CreditNoteLineSerializer(many=True, read_only=True)

    class Meta:
        model = SalesCreditNote
        fields = ["id", "number", "date", "invoice", "invoice_number", "customer",
                  "customer_name", "reason", "total", "created_by_name", "created_at",
                  "lines"]  # fmt: skip
        read_only_fields = fields

    def get_created_by_name(self, obj: SalesCreditNote) -> str:
        return _name(obj.created_by)


class InvoiceSerializer(serializers.ModelSerializer[SalesInvoice]):
    order_number = serializers.CharField(source="order.number", read_only=True)
    customer_name = serializers.CharField(source="customer.name", read_only=True)
    branch_code = serializers.CharField(source="branch.code", read_only=True)
    lines = SalesInvoiceLineSerializer(many=True, read_only=True)
    credit_notes = CreditNoteSerializer(many=True, read_only=True)
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = SalesInvoice
        fields = ["id", "number", "date", "due_date", "order", "order_number", "customer",
                  "customer_name", "branch", "branch_code", "warehouse", "currency",
                  "subtotal", "discount_total", "total", "credited_total", "note", "created_by_name",
                  "created_at", "lines", "credit_notes"]  # fmt: skip
        read_only_fields = fields

    def get_created_by_name(self, obj: SalesInvoice) -> str:
        return _name(obj.created_by)


class SalesOrderSerializer(_HeaderMixin, serializers.ModelSerializer[SalesOrder]):
    lines = SalesOrderLineSerializer(many=True, read_only=True)
    quotation_number = serializers.CharField(source="quotation.number", read_only=True, default="")
    confirmed_by_name = serializers.SerializerMethodField()
    credit_override_reason = serializers.CharField(
        source="credit_override.reason", read_only=True, default=""
    )
    invoices = serializers.SerializerMethodField()

    class Meta:
        model = SalesOrder
        fields = [
            *HEADER_FIELDS, "quotation", "quotation_number", "invoiced_total", "confirmed_at",
            "confirmed_by_name", "credit_override_reason", "cancelled_at", "cancelled_reason",
            "lines", "invoices",
        ]  # fmt: skip
        read_only_fields = fields

    def get_confirmed_by_name(self, obj: SalesOrder) -> str:
        return _name(obj.confirmed_by)

    def get_invoices(self, obj: SalesOrder) -> list[dict[str, Any]]:
        return [
            {"id": str(i.pk), "number": i.number, "date": i.date.isoformat(),
             "due_date": i.due_date.isoformat(), "total": str(i.total)}
            for i in obj.invoices.all()
        ]  # fmt: skip


class SalesOrderListSerializer(SalesOrderSerializer):
    class Meta(SalesOrderSerializer.Meta):
        fields = [f for f in SalesOrderSerializer.Meta.fields if f not in ("lines", "invoices")]
        read_only_fields = fields


# --- Input serializers -------------------------------------------------------------


class DocumentInputSerializer(serializers.Serializer[Any]):
    customer = OrganizationScopedPKField(queryset=Customer.objects.all())
    branch = OrganizationScopedPKField(queryset=Branch.objects.all())
    warehouse = OrganizationScopedPKField(queryset=Warehouse.objects.all())
    contact = OrganizationScopedPKField(
        queryset=CustomerContact.objects.all(), org_lookup="customer__organization_id",
        required=False, allow_null=True,
    )  # fmt: skip
    address = OrganizationScopedPKField(
        queryset=CustomerAddress.objects.all(), org_lookup="customer__organization_id",
        required=False, allow_null=True,
    )  # fmt: skip
    project_name = serializers.CharField(max_length=200, required=False, allow_blank=True)
    customer_reference = serializers.CharField(max_length=60, required=False, allow_blank=True)
    payment_terms_days = serializers.IntegerField(
        min_value=0, max_value=365, required=False, allow_null=True
    )
    terms = serializers.CharField(max_length=4000, required=False, allow_blank=True)
    note = serializers.CharField(max_length=500, required=False, allow_blank=True)
    valid_until = serializers.DateField(required=False, allow_null=True)
    lines = LineInputSerializer(many=True)

    def to_input(self) -> services.DocumentInput:
        v = self.validated_data
        return services.DocumentInput(
            customer=v["customer"], branch=v["branch"], warehouse=v["warehouse"],
            lines=[
                LineInput(variant=ln["variant"], quantity=ln["quantity"], unit=ln.get("unit"),
                          discount_percent=ln.get("discount_percent"),
                          unit_price=ln.get("unit_price"))
                for ln in v["lines"]
            ],
            contact=v.get("contact"), address=v.get("address"),
            project_name=v.get("project_name", ""),
            customer_reference=v.get("customer_reference", ""),
            payment_terms_days=v.get("payment_terms_days"), terms=v.get("terms", ""),
            note=v.get("note", ""), valid_until=v.get("valid_until"),
        )  # fmt: skip


class DocumentReasonSerializer(serializers.Serializer[Any]):
    reason = serializers.CharField(max_length=300)


class NoteSerializer(serializers.Serializer[Any]):
    note = serializers.CharField(max_length=300, required=False, allow_blank=True)


class AcceptSerializer(serializers.Serializer[Any]):
    customer_reference = serializers.CharField(max_length=60, required=False, allow_blank=True)


class ConfirmSerializer(serializers.Serializer[Any]):
    override_reason = serializers.CharField(max_length=300, required=False, allow_blank=True)


class SalesInvoiceLineInputSerializer(serializers.Serializer[Any]):
    order_line = serializers.UUIDField()
    quantity = serializers.DecimalField(max_digits=18, decimal_places=4, min_value=0)


class CreditNoteLineInputSerializer(serializers.Serializer[Any]):
    invoice_line = serializers.UUIDField()
    quantity = serializers.DecimalField(max_digits=18, decimal_places=4, min_value=0)
    restock = serializers.BooleanField(default=True)


class CreditDispositionInputSerializer(serializers.Serializer[Any]):
    line = serializers.UUIDField()
    disposition = serializers.ChoiceField(choices=["restocked", "damaged"])


class CreditNoteInputSerializer(serializers.Serializer[Any]):
    reason = serializers.CharField(max_length=300)
    date = serializers.DateField(required=False, allow_null=True)
    lines = CreditNoteLineInputSerializer(many=True, allow_empty=False)


class InvoiceInputSerializer(serializers.Serializer[Any]):
    lines = SalesInvoiceLineInputSerializer(many=True, required=False)
    date = serializers.DateField(required=False, allow_null=True)
    note = serializers.CharField(max_length=300, required=False, allow_blank=True)


# --- Views -------------------------------------------------------------------------

LIST_PARAMS = [
    OpenApiParameter("status", str),
    OpenApiParameter("customer", OpenApiTypes.UUID),
    OpenApiParameter("branch", OpenApiTypes.UUID),
    OpenApiParameter("search", str, description="Number, customer or project"),
]


class _Documents(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet[Any]):
    permission_classes = [IsAuthenticated, ActionPermission]
    model: Any

    def _base(self) -> QuerySet[Any]:
        code = "sales.view"
        return self.model.objects.filter(
            organization_id=current_org_id(self.request),
            branch_id__in=scoped_branches(self.request.user, code).values("id"),
        ).select_related("branch", "warehouse", "customer", "contact", "created_by")

    def _filter(self, qs: QuerySet[Any]) -> QuerySet[Any]:
        params = self.request.query_params
        if params.get("status"):
            qs = qs.filter(status__in=params["status"].split(","))
        for name in ("customer", "branch"):
            value = uuid_param(self.request, name)
            if value:
                qs = qs.filter(**{f"{name}_id": value})
        search = (params.get("search") or "").strip()
        if search:
            qs = qs.filter(
                Q(number__icontains=search)
                | Q(customer_name__icontains=search)
                | Q(project_name__icontains=search)
                | Q(customer_reference__icontains=search)
            )
        return qs

    def _input(self, request: Request) -> services.DocumentInput:
        data = DocumentInputSerializer(data=request.data, context={"request": request})
        data.is_valid(raise_exception=True)
        return data.to_input()

    def _respond(self, obj: Any, status_code: int = 200) -> Response:
        fresh = self.get_queryset().get(pk=obj.pk)
        return Response(self.get_serializer(fresh).data, status=status_code)


@extend_schema(parameters=LIST_PARAMS)
class QuotationViewSet(_Documents):
    model = Quotation
    queryset = Quotation.objects.none()
    serializer_class = QuotationSerializer
    action_permissions = {
        "list": "sales.view", "retrieve": "sales.view", "create": "sales.create",
        "update": "sales.create", "submit": "sales.create", "approve": "sales.approve",
        "reject": "sales.approve", "revise": "sales.create", "accept": "sales.create",
        "cancel": "sales.create", "convert": "sales.create", "pdf": "sales.view",
    }  # fmt: skip

    def get_serializer_class(self) -> Any:
        return QuotationListSerializer if self.action == "list" else QuotationSerializer

    def get_queryset(self) -> QuerySet[Quotation]:
        qs = self._base().select_related("approved_by", "sales_order")
        if self.action == "list":
            return self._filter(qs)
        return qs.prefetch_related("lines__variant", "lines__unit")

    def _writable(self, request: Request, quotation: Quotation, code: str = "sales.create") -> None:
        require_scope(request.user, code, branch=quotation.branch)

    @extend_schema(request=DocumentInputSerializer, responses={201: QuotationSerializer})
    def create(self, request: Request) -> Response:
        quotation = services.create_quotation(self._input(request), user=request.user,
                                              request=request)  # fmt: skip
        return self._respond(quotation, 201)

    @extend_schema(request=DocumentInputSerializer, responses=QuotationSerializer)
    def update(self, request: Request, pk: Any = None) -> Response:
        quotation = self.get_object()
        self._writable(request, quotation)
        quotation = services.update_quotation(quotation, self._input(request), user=request.user,
                                              request=request)  # fmt: skip
        return self._respond(quotation)

    @extend_schema(request=None, responses=QuotationSerializer)
    @action(detail=True, methods=["post"])
    def submit(self, request: Request, pk: Any = None) -> Response:
        quotation = self.get_object()
        self._writable(request, quotation)
        return self._respond(services.submit_quotation(quotation, user=request.user,
                                                       request=request))  # fmt: skip

    @extend_schema(request=NoteSerializer, responses=QuotationSerializer)
    @action(detail=True, methods=["post"])
    def approve(self, request: Request, pk: Any = None) -> Response:
        data = NoteSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        quotation = services.approve_quotation(
            self.get_object(), user=request.user, note=data.validated_data.get("note", ""),
            request=request,
        )  # fmt: skip
        return self._respond(quotation)

    @extend_schema(request=DocumentReasonSerializer, responses=QuotationSerializer)
    @action(detail=True, methods=["post"])
    def reject(self, request: Request, pk: Any = None) -> Response:
        data = DocumentReasonSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        return self._respond(services.reject_quotation(
            self.get_object(), user=request.user, reason=data.validated_data["reason"],
            request=request,
        ))  # fmt: skip

    @extend_schema(request=None, responses=QuotationSerializer)
    @action(detail=True, methods=["post"])
    def revise(self, request: Request, pk: Any = None) -> Response:
        quotation = self.get_object()
        self._writable(request, quotation)
        return self._respond(services.revise_quotation(quotation, user=request.user,
                                                       request=request))  # fmt: skip

    @extend_schema(request=AcceptSerializer, responses=QuotationSerializer)
    @action(detail=True, methods=["post"])
    def accept(self, request: Request, pk: Any = None) -> Response:
        quotation = self.get_object()
        self._writable(request, quotation)
        data = AcceptSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        return self._respond(services.accept_quotation(
            quotation, user=request.user,
            customer_reference=data.validated_data.get("customer_reference", ""), request=request,
        ))  # fmt: skip

    @extend_schema(request=DocumentReasonSerializer, responses=QuotationSerializer)
    @action(detail=True, methods=["post"])
    def cancel(self, request: Request, pk: Any = None) -> Response:
        quotation = self.get_object()
        self._writable(request, quotation)
        data = DocumentReasonSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        return self._respond(services.cancel_quotation(
            quotation, user=request.user, reason=data.validated_data["reason"], request=request,
        ))  # fmt: skip

    @extend_schema(responses={(200, "application/pdf"): OpenApiTypes.BINARY})
    @action(detail=True, methods=["get"])
    def pdf(self, request: Request, pk: Any = None) -> HttpResponse:
        """The quotation as a PDF, exactly as stored."""
        from apps.organizations.models import Organization

        from .pdf import quotation_pdf

        quotation = self.get_object()
        content = quotation_pdf(
            quotation,
            organization_name=Organization.objects.get(pk=quotation.organization_id).name,
            branch_name=quotation.branch.name,
        )
        response = HttpResponse(content, content_type="application/pdf")
        response["Content-Disposition"] = f'inline; filename="{quotation.number}.pdf"'
        return response

    @extend_schema(request=None, responses={201: SalesOrderSerializer})
    @action(detail=True, methods=["post"])
    def convert(self, request: Request, pk: Any = None) -> Response:
        order = services.convert_quotation(self.get_object(), user=request.user, request=request)
        fresh = SalesOrderViewSet.detail_queryset(request).get(pk=order.pk)
        return Response(SalesOrderSerializer(fresh, context={"request": request}).data, status=201)


@extend_schema(parameters=LIST_PARAMS)
class SalesOrderViewSet(_Documents):
    model = SalesOrder
    queryset = SalesOrder.objects.none()
    serializer_class = SalesOrderSerializer
    action_permissions = {
        "list": "sales.view", "retrieve": "sales.view", "create": "sales.create",
        "confirm": "sales.create", "invoice": "orders.fulfil", "cancel": "sales.cancel",
        "credit_check": "sales.view", "places": "sales.create",
    }  # fmt: skip

    @staticmethod
    def detail_queryset(request: Request) -> QuerySet[SalesOrder]:
        return SalesOrder.objects.filter(organization_id=current_org_id(request)).select_related(
            "branch", "warehouse", "customer", "contact", "created_by", "confirmed_by",
            "quotation", "credit_override",
        ).prefetch_related("lines__variant", "lines__unit", "invoices")  # fmt: skip

    def get_serializer_class(self) -> Any:
        return SalesOrderListSerializer if self.action == "list" else SalesOrderSerializer

    def get_queryset(self) -> QuerySet[SalesOrder]:
        qs = self._base().select_related("quotation", "confirmed_by", "credit_override")
        if self.action == "list":
            return self._filter(qs)
        return qs.prefetch_related("lines__variant", "lines__unit", "invoices")

    @extend_schema(request=DocumentInputSerializer, responses={201: SalesOrderSerializer})
    def create(self, request: Request) -> Response:
        order = services.create_order(self._input(request), user=request.user, request=request)
        return self._respond(order, 201)

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    @action(detail=False, methods=["get"])
    def places(self, request: Request) -> Response:
        """Branches where the caller may take quotations and orders, and the active
        warehouses that can supply them (sales staff need not see warehouse setup)."""
        branches = scoped_branches(request.user, "sales.create").filter(is_active=True)
        warehouses = Warehouse.objects.filter(
            organization_id=current_org_id(request), is_active=True
        ).order_by("code")
        return Response({
            "branches": [{"id": str(b.pk), "code": b.code, "name": b.name}
                         for b in branches.order_by("code")],
            "warehouses": [{"id": str(w.pk), "code": w.code, "name": w.name,
                            "branch": str(w.branch_id) if w.branch_id else None}
                           for w in warehouses],
        })  # fmt: skip

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    @action(detail=True, methods=["get"], url_path="credit-check")
    def credit_check(self, request: Request, pk: Any = None) -> Response:
        """What confirming would do to the customer's credit (nothing is reserved)."""
        order = self.get_object()
        current = credit.exposure(order.customer)
        after = current.exposure + (order.total if order.status == "draft" else 0)
        return Response({
            **current.as_dict(),
            "order_amount": str(order.total),
            "exposure_after": str(after),
            "within_limit": not current.on_hold and after <= current.credit_limit,
        })  # fmt: skip

    @extend_schema(request=ConfirmSerializer, responses=SalesOrderSerializer)
    @action(detail=True, methods=["post"])
    def confirm(self, request: Request, pk: Any = None) -> Response:
        order = self.get_object()
        require_scope(request.user, "sales.create", branch=order.branch)
        data = ConfirmSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        order = services.confirm_order(
            order, user=request.user,
            override_reason=data.validated_data.get("override_reason", ""), request=request,
        )  # fmt: skip
        return self._respond(order)

    @extend_schema(request=InvoiceInputSerializer, responses={201: InvoiceSerializer})
    @action(detail=True, methods=["post"])
    def invoice(self, request: Request, pk: Any = None) -> Response:
        order = self.get_object()
        require_scope(request.user, "orders.fulfil", branch=order.branch)
        data = InvoiceInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        lines = None
        if v.get("lines"):
            by_id = {ln.pk: ln for ln in order.lines.all()}
            lines = []
            for item in v["lines"]:
                line = by_id.get(item["order_line"])
                if line is None:
                    raise services.OrderError("That line is not on this order.", "invalid_line")
                lines.append(services.InvoiceLineInput(line, item["quantity"]))
        invoice = services.invoice_order(
            order, user=request.user, lines=lines, date=v.get("date"), note=v.get("note", ""),
            request=request,
        )  # fmt: skip
        fresh = SalesInvoice.objects.select_related("order", "customer", "branch", "created_by")
        return Response(
            InvoiceSerializer(fresh.get(pk=invoice.pk), context={"request": request}).data,
            status=201,
        )

    @extend_schema(request=DocumentReasonSerializer, responses=SalesOrderSerializer)
    @action(detail=True, methods=["post"])
    def cancel(self, request: Request, pk: Any = None) -> Response:
        order = self.get_object()
        require_scope(request.user, "sales.cancel", branch=order.branch)
        data = DocumentReasonSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        return self._respond(services.cancel_order(
            order, user=request.user, reason=data.validated_data["reason"], request=request,
        ))  # fmt: skip


@extend_schema_view(list=extend_schema(parameters=[
    OpenApiParameter("customer", OpenApiTypes.UUID), OpenApiParameter("order", OpenApiTypes.UUID),
    OpenApiParameter("credit_pending", bool),
]))  # fmt: skip
class SalesInvoiceViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet[SalesInvoice]
):
    permission_classes = [IsAuthenticated, ActionPermission]
    action_permissions = {
        "list": "sales.view", "retrieve": "sales.view", "credit_note": "sales.refund",
        "credit_disposition": "inventory.approve",
    }  # fmt: skip
    serializer_class = InvoiceSerializer
    queryset = SalesInvoice.objects.none()

    def get_queryset(self) -> QuerySet[SalesInvoice]:
        if self.action == "credit_disposition":
            from apps.access.services import scoped_warehouses

            place: dict[str, Any] = {
                "warehouse_id__in": scoped_warehouses(self.request.user, "inventory.approve")
            }
        else:
            place = {"branch_id__in": scoped_branches(self.request.user, "sales.view").values("id")}
        qs = SalesInvoice.objects.filter(
            organization_id=current_org_id(self.request), **place
        ).select_related("order", "customer", "branch", "created_by")
        for name in ("customer", "order"):
            value = uuid_param(self.request, name)
            if value:
                qs = qs.filter(**{f"{name}_id": value})
        if self.request.query_params.get("credit_pending") == "true":
            qs = qs.filter(credit_notes__lines__disposition="pending").distinct()
        return qs.prefetch_related(
            "lines__order_line__unit", "lines__order_line__variant",
            "credit_notes__lines__invoice_line__order_line", "credit_notes__customer",
            "credit_notes__created_by", "credit_notes__invoice",
            "credit_notes__lines__disposition_by",
        )  # fmt: skip

    @extend_schema(request=CreditDispositionInputSerializer, responses={200: InvoiceSerializer})
    @action(detail=True, methods=["post"], url_path="credit-disposition")
    def credit_disposition(self, request: Request, pk: Any = None) -> Response:
        """Inspect goods a credit note took back: restock them or mark them damaged."""
        invoice = self.get_object()
        data = CreditDispositionInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        line = SalesCreditNoteLine.objects.filter(
            pk=data.validated_data["line"], credit_note__invoice=invoice
        ).first()
        if line is None:
            raise services.OrderError("That line is not on this invoice's credit notes.",
                                      "invalid_line")  # fmt: skip
        services.set_credit_disposition(
            line=line, user=request.user, disposition=data.validated_data["disposition"],
            request=request,
        )  # fmt: skip
        return Response(InvoiceSerializer(self.get_queryset().get(pk=invoice.pk)).data)

    @extend_schema(request=CreditNoteInputSerializer, responses={201: CreditNoteSerializer})
    @action(detail=True, methods=["post"], url_path="credit-note")
    def credit_note(self, request: Request, pk: Any = None) -> Response:
        """Credit all or part of the invoice; goods may go back to stock."""
        invoice = self.get_object()
        data = CreditNoteInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        by_id = {ln.pk: ln for ln in invoice.lines.all()}
        lines = []
        for item in v["lines"]:
            line = by_id.get(item["invoice_line"])
            if line is None:
                raise services.OrderError("That line is not on this invoice.", "invalid_line")
            lines.append(services.CreditLineInput(line, item["quantity"], item["restock"]))
        note = services.create_credit_note(
            invoice, user=request.user, reason=v["reason"], lines=lines, date=v.get("date"),
            request=request,
        )  # fmt: skip
        return Response(CreditNoteSerializer(note).data, status=201)
