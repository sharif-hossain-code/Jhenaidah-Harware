"""Supplier and supplier-product reference API."""

from __future__ import annotations

from typing import Any

from django.db.models import Q, QuerySet
from rest_framework import mixins, serializers

from apps.access.permissions import current_org_id
from apps.access.viewsets import ArchiveActionsMixin, OrganizationModelViewSet, crud_permissions
from apps.catalog.models import ProductVariant, UnitConversion, UnitOfMeasure
from apps.core.serializers import OrganizationScopedPKField, uuid_param

from .models import Supplier, SupplierContact, SupplierProduct


class SupplierSerializer(serializers.ModelSerializer[Supplier]):
    class Meta:
        model = Supplier
        fields = [
            "id",
            "code",
            "name",
            "name_ar",
            "currency",
            "phone",
            "email",
            "address",
            "tax_number",
            "payment_terms_days",
            "notes",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "is_active", "created_at", "updated_at"]

    def validate_code(self, value: str) -> str:
        value = value.strip().upper()
        qs = Supplier.objects.filter(
            organization_id=current_org_id(self.context["request"]), code__iexact=value
        )
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("This code is already in use.")
        return value

    def validate_currency(self, value: str) -> str:
        value = value.strip().upper()
        if len(value) != 3 or not value.isalpha():
            raise serializers.ValidationError("Use a three-letter ISO currency code.")
        return value


class SupplierProductSerializer(serializers.ModelSerializer[SupplierProduct]):
    supplier = OrganizationScopedPKField(queryset=Supplier.objects.all())
    variant = OrganizationScopedPKField(queryset=ProductVariant.objects.all())
    purchase_unit = OrganizationScopedPKField(
        queryset=UnitOfMeasure.objects.all(), allow_null=True, required=False
    )
    supplier_name = serializers.CharField(source="supplier.name", read_only=True)
    sku = serializers.CharField(source="variant.sku", read_only=True)
    purchase_unit_code = serializers.CharField(
        source="purchase_unit.code", read_only=True, default=None
    )

    class Meta:
        model = SupplierProduct
        fields = [
            "id", "supplier", "supplier_name", "variant", "sku", "supplier_sku",
            "purchase_unit", "purchase_unit_code", "purchase_unit_factor", "last_cost",
            "currency", "lead_time_days", "is_preferred", "created_at", "updated_at",
        ]  # fmt: skip
        # The factor is copied from the product's conversion, never typed in.
        read_only_fields = ["id", "purchase_unit_factor", "created_at", "updated_at"]

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        instance = self.instance
        supplier = attrs.get("supplier") or instance.supplier  # type: ignore[union-attr]
        variant = attrs.get("variant") or instance.variant  # type: ignore[union-attr]
        if instance is not None and (supplier != instance.supplier or variant != instance.variant):
            raise serializers.ValidationError(
                "Supplier and item cannot be changed; add a new reference."
            )
        if instance is None:
            if SupplierProduct.objects.filter(supplier=supplier, variant=variant).exists():
                raise serializers.ValidationError(
                    "This supplier already has a reference for this item."
                )
            attrs.setdefault("currency", supplier.currency)
        if "purchase_unit" in attrs:
            unit = attrs["purchase_unit"]
            product = variant.product
            if unit is None or unit.pk == product.base_unit_id:
                attrs["purchase_unit_factor"] = 1
            else:
                conversion = UnitConversion.objects.filter(
                    product=product, unit=unit, is_active=True, can_purchase=True
                ).first()
                if conversion is None:
                    raise serializers.ValidationError(
                        {"purchase_unit": f"{product.name} is not purchased in {unit.code}."}
                    )
                attrs["purchase_unit_factor"] = conversion.factor
        return attrs


class SupplierViewSet(ArchiveActionsMixin, OrganizationModelViewSet):
    queryset = Supplier.objects.none()
    serializer_class = SupplierSerializer
    action_permissions = crud_permissions(
        "suppliers.view", "suppliers.manage",
        archive="suppliers.manage", unarchive="suppliers.manage",
    )  # fmt: skip
    audit_prefix = "supplier"

    def filter_list(self, qs: QuerySet[Any]) -> QuerySet[Any]:
        qs = super().filter_list(qs)
        search = (self.request.query_params.get("search") or "").strip()
        if search:
            qs = qs.filter(Q(code__icontains=search) | Q(name__icontains=search))
        return qs


class SupplierProductViewSet(OrganizationModelViewSet, mixins.DestroyModelMixin):
    """Filter with ``?supplier=`` or ``?variant=`` or ``?product=``."""

    queryset = SupplierProduct.objects.none()
    serializer_class = SupplierProductSerializer
    action_permissions = crud_permissions(
        "suppliers.view", "suppliers.manage", destroy="suppliers.manage"
    )
    audit_prefix = "supplier_product"
    org_lookup = "supplier__organization_id"
    sets_organization = False

    def select_related_fields(self) -> list[str]:
        return ["supplier", "variant", "purchase_unit"]

    def filter_list(self, qs: QuerySet[Any]) -> QuerySet[Any]:
        for param, lookup in (
            ("supplier", "supplier_id"),
            ("variant", "variant_id"),
            ("product", "variant__product_id"),
        ):
            value = uuid_param(self.request, param)
            if value:
                qs = qs.filter(**{lookup: value})
        return qs


class SupplierContactSerializer(serializers.ModelSerializer[SupplierContact]):
    supplier = OrganizationScopedPKField(queryset=Supplier.objects.all())

    class Meta:
        model = SupplierContact
        fields = ["id", "supplier", "name", "role", "phone", "email", "is_primary",
                  "created_at", "updated_at"]  # fmt: skip
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if (
            self.instance is not None
            and "supplier" in attrs
            and attrs["supplier"] != self.instance.supplier
        ):
            raise serializers.ValidationError({"supplier": "Cannot be changed."})
        return attrs


class SupplierContactViewSet(OrganizationModelViewSet, mixins.DestroyModelMixin):
    """People to call at a supplier. Filter with ``?supplier=``."""

    queryset = SupplierContact.objects.none()
    serializer_class = SupplierContactSerializer
    action_permissions = crud_permissions(
        "suppliers.view", "suppliers.manage", destroy="suppliers.manage"
    )
    audit_prefix = "supplier_contact"
    org_lookup = "supplier__organization_id"
    sets_organization = False

    def filter_list(self, qs: QuerySet[Any]) -> QuerySet[Any]:
        supplier = uuid_param(self.request, "supplier")
        return qs.filter(supplier_id=supplier) if supplier else qs
