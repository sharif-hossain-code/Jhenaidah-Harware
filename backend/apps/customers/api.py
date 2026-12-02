"""Customers, groups, contacts, addresses, credit, statements, purchase history and
the communication log (Phase 2, extended in Phase 8)."""

from __future__ import annotations

import datetime
from typing import Any

from django.db.models import Q, QuerySet
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response

from apps.access.permissions import ActionPermission, current_org_id
from apps.access.services import scoped_branches
from apps.access.viewsets import ArchiveActionsMixin, OrganizationModelViewSet, crud_permissions
from apps.audit.services import record_event
from apps.core.serializers import OrganizationScopedPKField, uuid_param

from . import services
from .models import (
    Communication,
    CreditChange,
    Customer,
    CustomerAddress,
    CustomerContact,
    CustomerGroup,
)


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
            "commercial_registration", "tax_number", "notes",
            "payment_terms_days", "credit_limit", "credit_hold", "credit_hold_reason",
            "created_at", "updated_at",
        ]  # fmt: skip
        # Credit fields change only through ``set-credit``, which keeps a history.
        read_only_fields = [
            "id", "is_active", "payment_terms_days", "credit_limit", "credit_hold",
            "credit_hold_reason", "created_at", "updated_at",
        ]  # fmt: skip

    def validate_code(self, value: str) -> str:
        return _unique_code(Customer, self, value)


class CustomerGroupViewSet(OrganizationModelViewSet):
    queryset = CustomerGroup.objects.none()
    serializer_class = CustomerGroupSerializer
    action_permissions = crud_permissions("customers.view", "customers.manage")
    audit_prefix = "customer_group"
    pagination_class = None


def _name(user: Any) -> str:
    return (user.get_full_name() or user.username) if user else ""


def _iso(value: Any) -> str | None:
    return value.isoformat() if value else None


def _date(request: Request, name: str, default: datetime.date) -> datetime.date:
    raw = request.query_params.get(name)
    if not raw:
        return default
    try:
        return datetime.date.fromisoformat(raw)
    except ValueError as exc:
        raise serializers.ValidationError({name: "Use YYYY-MM-DD."}) from exc


class SetCreditSerializer(serializers.Serializer[Any]):
    credit_limit = serializers.DecimalField(
        max_digits=14,
        decimal_places=2,
        min_value=0,
        required=False,
    )
    payment_terms_days = serializers.IntegerField(min_value=0, max_value=365, required=False)
    credit_hold = serializers.BooleanField(required=False)
    hold_reason = serializers.CharField(max_length=300, required=False, allow_blank=True)
    reason = serializers.CharField(max_length=300)


class CreditChangeSerializer(serializers.ModelSerializer[CreditChange]):
    changed_by_name = serializers.SerializerMethodField()

    class Meta:
        model = CreditChange
        fields = [
            "id", "created_at", "credit_limit_before", "credit_limit_after", "terms_before",
            "terms_after", "hold_before", "hold_after", "reason", "changed_by_name",
        ]  # fmt: skip
        read_only_fields = fields

    def get_changed_by_name(self, obj: CreditChange) -> str:
        return _name(obj.changed_by)


class CommunicationSerializer(serializers.ModelSerializer[Communication]):
    customer = OrganizationScopedPKField(queryset=Customer.objects.all())
    contact = OrganizationScopedPKField(
        queryset=CustomerContact.objects.all(), org_lookup="customer__organization_id",
        required=False, allow_null=True,
    )  # fmt: skip
    contact_name = serializers.CharField(source="contact.name", read_only=True, default="")
    recorded_by_name = serializers.SerializerMethodField()

    class Meta:
        model = Communication
        fields = ["id", "customer", "contact", "contact_name", "kind", "outgoing", "subject",
                  "body", "occurred_at", "follow_up_on", "automatic", "recorded_by_name",
                  "created_at"]  # fmt: skip
        read_only_fields = ["id", "automatic", "created_at"]

    def get_recorded_by_name(self, obj: Communication) -> str:
        return _name(obj.recorded_by) if obj.recorded_by_id else "System"

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        contact = attrs.get("contact")
        if contact is not None and contact.customer_id != attrs["customer"].pk:
            raise serializers.ValidationError({"contact": "Not one of this customer's contacts."})
        if attrs.get("kind") == "reminder":
            raise serializers.ValidationError({"kind": "Reminders are sent with send-reminder."})
        if attrs["occurred_at"] > timezone.now() + datetime.timedelta(minutes=5):
            raise serializers.ValidationError({"occurred_at": "Cannot be in the future."})
        return attrs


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
        credit="customers.view", set_credit="customers.credit",
        statement="customers.view", history="customers.view",
        price_lists="customers.view", send_reminder="customers.manage",
    )  # fmt: skip
    organization_wide_actions = OrganizationModelViewSet.organization_wide_actions | {"set_credit"}
    audit_prefix = "customer"

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    @action(detail=True, methods=["get"])
    def credit(self, request: Request, pk: Any = None) -> Response:
        """Credit limit, terms, hold, exposure and its parts, overrides and changes."""
        from apps.orders.credit import exposure
        from apps.orders.models import CreditOverride, SalesOrder

        customer = self.get_object()
        overrides = CreditOverride.objects.filter(customer=customer).select_related("approved_by")[
            :20
        ]
        orders = {o.credit_override_id: o.number for o in SalesOrder.objects.filter(
            credit_override__in=overrides)}  # fmt: skip
        return Response({
            **exposure(customer).as_dict(),
            "changes": CreditChangeSerializer(customer.credit_changes.all()[:20], many=True).data,
            "overrides": [
                {
                    "id": str(o.pk), "at": o.created_at.isoformat(), "reason": o.reason,
                    "order": orders.get(o.pk, ""), "order_amount": str(o.order_amount),
                    "exposure": str(o.exposure), "credit_limit": str(o.credit_limit),
                    "on_hold": o.on_hold, "approved_by": _name(o.approved_by),
                }
                for o in overrides
            ],
        })  # fmt: skip

    @extend_schema(request=SetCreditSerializer, responses=CustomerSerializer)
    @action(detail=True, methods=["post"], url_path="set-credit")
    def set_credit(self, request: Request, pk: Any = None) -> Response:
        data = SetCreditSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        customer = services.set_credit(
            self.get_object(), user=request.user, reason=v["reason"],
            credit_limit=v.get("credit_limit"), payment_terms_days=v.get("payment_terms_days"),
            credit_hold=v.get("credit_hold"), hold_reason=v.get("hold_reason", ""),
            request=request,
        )  # fmt: skip
        return Response(self.get_serializer(customer).data)

    @extend_schema(
        parameters=[OpenApiParameter("date_from", OpenApiTypes.DATE),
                    OpenApiParameter("date_to", OpenApiTypes.DATE)],
        responses={200: OpenApiTypes.OBJECT},
    )  # fmt: skip
    @action(detail=True, methods=["get"])
    def statement(self, request: Request, pk: Any = None) -> Response:
        """The customer's account: movements in the range, open invoices and ageing."""
        from apps.accounting import reports
        from apps.accounting.posting import business_today

        customer = self.get_object()
        today = business_today()
        date_from = _date(request, "date_from", today.replace(day=1) - datetime.timedelta(days=90))
        date_to = _date(request, "date_to", today)
        if date_to < date_from:
            raise serializers.ValidationError({"date_to": "Must be on or after the start date."})
        org = customer.organization_id
        statement = reports.partner_statement(
            org, "receivable", party_id=customer.pk, date_from=date_from, date_to=date_to
        )
        items = reports.open_items(org, "receivable", party_id=customer.pk)
        for item in items:
            due = datetime.date.fromisoformat(item["due_date"] or item["date"])
            item["days_overdue"] = max((today - due).days, 0)
        return Response(statement | {
            "customer": customer.name, "code": customer.code, "open_items": items,
        })  # fmt: skip

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    @action(detail=True, methods=["get"])
    def history(self, request: Request, pk: Any = None) -> Response:
        """Purchases in branches where the caller may see sales."""
        customer = self.get_object()
        branches = scoped_branches(request.user, "sales.view").values("id")
        return Response({"rows": services.purchase_history(customer, branch_ids=branches)})

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    @action(detail=True, methods=["get"], url_path="price-lists")
    def price_lists(self, request: Request, pk: Any = None) -> Response:
        """Price lists assigned to the customer or to their group."""
        from apps.pricing.models import PriceList

        customer = self.get_object()
        cond = Q(customer=customer)
        if customer.group_id:
            cond |= Q(customer_group_id=customer.group_id)
        lists = PriceList.objects.filter(cond, organization_id=customer.organization_id)
        return Response({
            "price_type": customer.effective_price_type,
            "group": customer.group.name if customer.group else None,
            "lists": [
                {"id": str(pl.pk), "code": pl.code, "name": pl.name, "kind": pl.kind,
                 "is_active": pl.is_active, "valid_from": _iso(pl.valid_from),
                 "valid_to": _iso(pl.valid_to)}
                for pl in lists
            ],
        })  # fmt: skip

    @extend_schema(request=None, responses={200: OpenApiTypes.OBJECT})
    @action(detail=True, methods=["post"], url_path="send-reminder")
    def send_reminder(self, request: Request, pk: Any = None) -> Response:
        entry = services.send_reminder(self.get_object(), user=request.user, request=request)
        if entry is None:
            return Response({"sent": False, "detail": "Nothing is overdue."})
        return Response({"sent": True, "communication": CommunicationSerializer(entry).data})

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


class _CustomerChild(OrganizationModelViewSet):
    """Contacts and addresses: listed per customer, archived instead of deleted."""

    org_lookup = "customer__organization_id"
    sets_organization = False
    # Branch salespeople keep contact details current; archiving stays org-wide.
    organization_wide_actions = {"destroy", "archive", "unarchive"}

    def select_related_fields(self) -> list[str]:
        return ["customer"]

    def filter_list(self, qs: QuerySet[Any]) -> QuerySet[Any]:
        qs = super().filter_list(qs)
        customer = uuid_param(self.request, "customer")
        return qs.filter(customer_id=customer) if customer else qs


class CustomerContactSerializer(serializers.ModelSerializer[CustomerContact]):
    customer = OrganizationScopedPKField(queryset=Customer.objects.all())

    class Meta:
        model = CustomerContact
        fields = ["id", "customer", "name", "position", "phone", "email", "is_primary",
                  "is_active", "created_at", "updated_at"]  # fmt: skip
        read_only_fields = ["id", "is_active", "created_at", "updated_at"]

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        return _one_flagged(self, attrs, "is_primary", "primary contact")


class CustomerAddressSerializer(serializers.ModelSerializer[CustomerAddress]):
    customer = OrganizationScopedPKField(queryset=Customer.objects.all())
    text = serializers.CharField(source="as_text", read_only=True)

    class Meta:
        model = CustomerAddress
        fields = ["id", "customer", "label", "kind", "line1", "line2", "area", "city",
                  "country", "notes", "is_default", "is_active", "text", "created_at",
                  "updated_at"]  # fmt: skip
        read_only_fields = ["id", "is_active", "created_at", "updated_at"]

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        return _one_flagged(self, attrs, "is_default", "default address")


def _one_flagged(serializer: Any, attrs: dict[str, Any], flag: str, label: str) -> dict[str, Any]:
    """Setting a new primary contact or default address clears the old one."""
    instance = serializer.instance
    customer = attrs.get("customer") or (instance.customer if instance else None)
    if instance is not None and "customer" in attrs and attrs["customer"] != instance.customer:
        raise serializers.ValidationError({"customer": "Cannot be moved to another customer."})
    if attrs.get(flag) and customer is not None:
        model = serializer.Meta.model
        qs = model.objects.filter(customer=customer, **{flag: True})
        if instance is not None:
            qs = qs.exclude(pk=instance.pk)
        qs.update(**{flag: False})
    return attrs


@extend_schema(parameters=[OpenApiParameter("customer", OpenApiTypes.UUID)])
class ContactViewSet(ArchiveActionsMixin, _CustomerChild):
    queryset = CustomerContact.objects.none()
    serializer_class = CustomerContactSerializer
    pagination_class = None
    action_permissions = crud_permissions(
        "customers.view", "customers.manage",
        archive="customers.manage", unarchive="customers.manage",
    )  # fmt: skip
    audit_prefix = "customer_contact"


@extend_schema(parameters=[OpenApiParameter("customer", OpenApiTypes.UUID)])
class AddressViewSet(ArchiveActionsMixin, _CustomerChild):
    queryset = CustomerAddress.objects.none()
    serializer_class = CustomerAddressSerializer
    pagination_class = None
    action_permissions = crud_permissions(
        "customers.view", "customers.manage",
        archive="customers.manage", unarchive="customers.manage",
    )  # fmt: skip
    audit_prefix = "customer_address"


@extend_schema(parameters=[OpenApiParameter("customer", OpenApiTypes.UUID),
                           OpenApiParameter("kind", str)])  # fmt: skip
class CommunicationViewSet(
    mixins.ListModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet[Communication]
):
    """The communication log. Entries are added, never changed or deleted."""

    permission_classes = [IsAuthenticated, ActionPermission]
    action_permissions = {"list": "customers.view", "create": "customers.manage"}
    serializer_class = CommunicationSerializer
    queryset = Communication.objects.none()

    def get_queryset(self) -> QuerySet[Communication]:
        qs = Communication.objects.filter(
            customer__organization_id=current_org_id(self.request)
        ).select_related("contact", "recorded_by")
        customer = uuid_param(self.request, "customer")
        if customer:
            qs = qs.filter(customer_id=customer)
        kind = self.request.query_params.get("kind")
        if kind:
            qs = qs.filter(kind=kind)
        return qs

    def perform_create(self, serializer: Any) -> None:
        entry = serializer.save(recorded_by=self.request.user)
        record_event(
            "customer.communication_logged", actor=self.request.user, entity=entry.customer,
            request=self.request, metadata={"kind": entry.kind, "subject": entry.subject},
        )  # fmt: skip
