"""Price list API and the price quote endpoint."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from django.db.models import Count, Q, QuerySet
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import mixins, serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.permissions import ActionPermission, current_org_id, require_scope
from apps.access.services import get_grants, has_permission_anywhere, scoped_branches
from apps.access.viewsets import ArchiveActionsMixin, OrganizationModelViewSet, crud_permissions
from apps.catalog.models import ProductVariant, UnitConversion, UnitOfMeasure
from apps.core.decimals import QUANTITY_PLACES
from apps.core.serializers import OrganizationScopedPKField, uuid_param
from apps.customers.models import Customer, CustomerGroup
from apps.organizations.models import Branch

from .models import PriceList, PriceListKind, PriceListLine
from .services import PricingError, resolve_price


class PriceListSerializer(serializers.ModelSerializer[PriceList]):
    branch = OrganizationScopedPKField(
        queryset=Branch.objects.all(), allow_null=True, required=False
    )
    customer_group = OrganizationScopedPKField(
        queryset=CustomerGroup.objects.all(), allow_null=True, required=False
    )
    customer = OrganizationScopedPKField(
        queryset=Customer.objects.all(), allow_null=True, required=False
    )
    branch_name = serializers.CharField(source="branch.name", read_only=True, default=None)
    customer_group_name = serializers.CharField(
        source="customer_group.name", read_only=True, default=None
    )
    customer_name = serializers.CharField(source="customer.name", read_only=True, default=None)
    line_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = PriceList
        fields = [
            "id", "code", "name", "kind", "currency", "branch", "branch_name",
            "customer_group", "customer_group_name", "customer", "customer_name",
            "priority", "valid_from", "valid_to", "is_active", "line_count",
            "created_at", "updated_at",
        ]  # fmt: skip
        read_only_fields = ["id", "currency", "is_active", "created_at", "updated_at"]

    def validate_code(self, value: str) -> str:
        value = value.strip().upper()
        qs = PriceList.objects.filter(
            organization_id=current_org_id(self.context["request"]), code__iexact=value
        )
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("This code is already in use.")
        return value

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        def get(name: str) -> Any:
            return attrs[name] if name in attrs else getattr(self.instance, name, None)

        kind = get("kind")
        if self.instance is not None and "kind" in attrs and kind != self.instance.kind:
            raise serializers.ValidationError({"kind": "The kind of a price list cannot change."})
        customer, group = get("customer"), get("customer_group")
        errors: dict[str, str] = {}
        if kind == PriceListKind.CUSTOMER:
            if customer is None:
                errors["customer"] = "Choose the customer this list is for."
            if group is not None:
                errors["customer_group"] = "A customer list has no customer group."
        elif kind == PriceListKind.CUSTOMER_GROUP:
            if group is None:
                errors["customer_group"] = "Choose the customer group this list is for."
            if customer is not None:
                errors["customer"] = "A group list has no single customer."
        else:
            if customer is not None:
                errors["customer"] = "Only customer lists name a customer."
            if group is not None and kind != PriceListKind.PROMOTION:
                errors["customer_group"] = "Only group lists and promotions name a group."
        start, end = get("valid_from"), get("valid_to")
        if start and end and end < start:
            errors["valid_to"] = "The end date is before the start date."
        if errors:
            raise serializers.ValidationError(errors)
        return attrs


class PriceListLineSerializer(serializers.ModelSerializer[PriceListLine]):
    price_list = OrganizationScopedPKField(queryset=PriceList.objects.all())
    variant = OrganizationScopedPKField(queryset=ProductVariant.objects.all())
    unit = OrganizationScopedPKField(queryset=UnitOfMeasure.objects.all())
    sku = serializers.CharField(source="variant.sku", read_only=True)
    product_name = serializers.CharField(source="variant.display_name", read_only=True)
    unit_code = serializers.CharField(source="unit.code", read_only=True)
    min_quantity = serializers.DecimalField(
        max_digits=18, decimal_places=4, min_value=Decimal(0), default=Decimal(0)
    )
    price = serializers.DecimalField(max_digits=16, decimal_places=4, min_value=Decimal(0))

    class Meta:
        model = PriceListLine
        fields = [
            "id", "price_list", "variant", "sku", "product_name", "unit", "unit_code",
            "min_quantity", "price", "created_at", "updated_at",
        ]  # fmt: skip
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        def get(name: str) -> Any:
            return attrs[name] if name in attrs else getattr(self.instance, name, None)

        if (
            self.instance is not None
            and "price_list" in attrs
            and attrs["price_list"] != self.instance.price_list
        ):
            raise serializers.ValidationError({"price_list": "A line cannot move to another list."})
        variant, unit = get("variant"), get("unit")
        product = variant.product
        if (
            unit.pk != product.base_unit_id
            and not UnitConversion.objects.filter(
                product=product, unit=unit, is_active=True
            ).exists()
        ):
            raise serializers.ValidationError(
                {"unit": f"{product.name} has no conversion for {unit.code}."}
            )
        qs = PriceListLine.objects.filter(
            price_list=get("price_list"),
            variant=variant,
            unit=unit,
            min_quantity=get("min_quantity"),
        )
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError(
                "This list already has a price for this item, unit and quantity break."
            )
        return attrs


def _visible_lists(request: Request) -> QuerySet[PriceList]:
    """Organization-wide lists, plus branch lists in the caller's pricing.view scope."""
    user = request.user
    qs = PriceList.objects.filter(organization_id=current_org_id(request))
    if "pricing.view" in get_grants(user).organization_wide:
        return qs
    return qs.filter(Q(branch__isnull=True) | Q(branch__in=scoped_branches(user, "pricing.view")))


@extend_schema(
    parameters=[
        OpenApiParameter("kind", str),
        OpenApiParameter("branch", str),
        OpenApiParameter("is_active", bool),
        OpenApiParameter("search", str),
    ]
)
class PriceListViewSet(ArchiveActionsMixin, OrganizationModelViewSet):
    queryset = PriceList.objects.none()
    serializer_class = PriceListSerializer
    action_permissions = crud_permissions(
        "pricing.view", "pricing.manage", archive="pricing.manage", unarchive="pricing.manage"
    )
    audit_prefix = "price_list"

    def get_queryset(self) -> QuerySet[PriceList]:
        qs = _visible_lists(self.request).select_related("branch", "customer_group", "customer")
        qs = qs.annotate(line_count=Count("lines")).order_by("kind", "-priority", "code")
        qs = self.filter_list(qs)
        params = self.request.query_params
        if params.get("kind"):
            qs = qs.filter(kind=params["kind"])
        branch = uuid_param(self.request, "branch")
        if branch:
            qs = qs.filter(branch_id=branch)
        search = (params.get("search") or "").strip()
        if search:
            qs = qs.filter(Q(code__icontains=search) | Q(name__icontains=search))
        return qs

    def save_kwargs(self) -> dict[str, Any]:
        user: Any = self.request.user
        return {**super().save_kwargs(), "currency": user.organization.currency}


class PriceListLineViewSet(OrganizationModelViewSet, mixins.DestroyModelMixin):
    """Filter with ``?price_list=`` and/or ``?variant=``. Lines can be deleted;
    documents keep their own price snapshot."""

    queryset = PriceListLine.objects.none()
    serializer_class = PriceListLineSerializer
    action_permissions = crud_permissions(
        "pricing.view", "pricing.manage", destroy="pricing.manage"
    )
    audit_prefix = "price_list_line"
    sets_organization = False

    def get_queryset(self) -> QuerySet[PriceListLine]:
        qs = PriceListLine.objects.filter(price_list__in=_visible_lists(self.request))
        qs = qs.select_related("variant__product", "unit", "price_list")
        for param, lookup in (("price_list", "price_list_id"), ("variant", "variant_id")):
            value = uuid_param(self.request, param)
            if value:
                qs = qs.filter(**{lookup: value})
        return qs


# --- Quote -------------------------------------------------------------------


class QuoteRequestSerializer(serializers.Serializer[Any]):
    variant = OrganizationScopedPKField(queryset=ProductVariant.objects.all())
    quantity = serializers.DecimalField(max_digits=18, decimal_places=4, min_value=QUANTITY_PLACES)
    unit = OrganizationScopedPKField(
        queryset=UnitOfMeasure.objects.all(), required=False, allow_null=True
    )
    branch = OrganizationScopedPKField(
        queryset=Branch.objects.all(), required=False, allow_null=True
    )
    customer = OrganizationScopedPKField(
        queryset=Customer.objects.all(), required=False, allow_null=True
    )
    date = serializers.DateField(required=False, allow_null=True)
    requested_unit_price = serializers.DecimalField(
        max_digits=16, decimal_places=4, min_value=Decimal(0), required=False, allow_null=True
    )


class QuoteSerializer(serializers.Serializer[Any]):
    variant_id = serializers.UUIDField()
    sku = serializers.CharField()
    product_name = serializers.CharField()
    unit_id = serializers.UUIDField()
    unit_code = serializers.CharField()
    quantity = serializers.DecimalField(max_digits=18, decimal_places=4)
    factor = serializers.DecimalField(max_digits=18, decimal_places=6)
    base_quantity = serializers.DecimalField(max_digits=18, decimal_places=4)
    currency = serializers.CharField()
    resolved_unit_price = serializers.DecimalField(max_digits=16, decimal_places=4)
    unit_price = serializers.DecimalField(max_digits=16, decimal_places=4)
    minimum_unit_price = serializers.DecimalField(max_digits=16, decimal_places=4, allow_null=True)
    line_total = serializers.DecimalField(max_digits=18, decimal_places=2)
    source = serializers.CharField()  # type: ignore[assignment]
    price_list_id = serializers.UUIDField(allow_null=True)
    price_list_code = serializers.CharField(allow_null=True)
    price_list_line_id = serializers.UUIDField(allow_null=True)
    quantity_break = serializers.DecimalField(max_digits=18, decimal_places=4, allow_null=True)
    overridden = serializers.BooleanField()
    price_date = serializers.DateField()
    customer_id = serializers.UUIDField(allow_null=True)
    branch_id = serializers.UUIDField(allow_null=True)


class QuoteView(APIView):
    """Price one line exactly as a sale would. Nothing is saved.

    A branch must be in the caller's ``products.view`` scope. Pricing for a named
    customer needs ``customers.view``. A ``requested_unit_price`` that differs
    from the resolved price is a manual override: it needs ``sales.discount`` in
    the branch (and ``pricing.override_minimum`` below the minimum price), and a
    refused override answers 403 and is written to the audit log.
    """

    permission_classes = [IsAuthenticated, ActionPermission]
    action_permissions = {"post": "products.view"}

    @extend_schema(request=QuoteRequestSerializer, responses=QuoteSerializer)
    def post(self, request: Request) -> Response:
        payload = QuoteRequestSerializer(data=request.data, context={"request": request})
        payload.is_valid(raise_exception=True)
        data = payload.validated_data
        branch, customer = data.get("branch"), data.get("customer")
        if branch is not None:
            require_scope(request.user, "products.view", branch=branch)
        if customer is not None and not has_permission_anywhere(request.user, "customers.view"):
            raise PermissionDenied("You cannot price for a named customer.")
        try:
            quote = resolve_price(
                data["variant"],
                quantity=data["quantity"],
                unit=data.get("unit"),
                branch=branch,
                customer=customer,
                on_date=data.get("date"),
                requested_unit_price=data.get("requested_unit_price"),
                user=request.user,
                request=request,
            )
        except PricingError as exc:
            raise serializers.ValidationError({"non_field_errors": [str(exc)]}) from exc
        return Response(QuoteSerializer(quote).data)


__all__ = ["PriceListLineViewSet", "PriceListViewSet", "QuoteView"]
