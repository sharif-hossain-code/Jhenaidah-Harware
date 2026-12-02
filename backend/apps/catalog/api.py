"""Catalogue API: categories, brands, units, products, variants and their details."""

from __future__ import annotations

from typing import Any

from django.db import transaction
from django.db.models import Prefetch, Q, QuerySet
from django.http import HttpResponse
from django.utils.text import slugify
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import mixins, serializers
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.parsers import JSONParser, MultiPartParser
from rest_framework.request import Request
from rest_framework.response import Response

from apps.access.permissions import current_org_id
from apps.access.services import has_permission, has_permission_anywhere
from apps.access.viewsets import ArchiveActionsMixin, OrganizationModelViewSet, crud_permissions
from apps.audit.services import record_event
from apps.core.serializers import OrganizationScopedPKField, uuid_param

from . import importexport
from .models import (
    Barcode,
    Brand,
    Category,
    Product,
    ProductMedia,
    ProductSpecification,
    ProductVariant,
    UnitConversion,
    UnitOfMeasure,
)

COST_FIELDS = ("purchase_price", "standard_cost")
FIXED_CONVERSION = "Conversions cannot be changed. Deactivate this one and add a new one."
FIXED_BASE_UNIT = "The base unit cannot change once conversions or prices exist."


def _org(serializer: serializers.Serializer[Any]) -> Any:
    return current_org_id(serializer.context["request"])


def _conflict(qs: QuerySet[Any], instance: Any, message: str) -> None:
    if instance is not None:
        qs = qs.exclude(pk=instance.pk)
    if qs.exists():
        raise serializers.ValidationError(message)


def _has_stock_history(product: Product) -> bool:
    from apps.inventory.models import StockMovement

    return StockMovement.objects.filter(variant__product=product).exists()


def can_view_cost(request: Request) -> bool:
    return has_permission_anywhere(request.user, "products.view_cost")


# --- Taxonomy and units ------------------------------------------------------


class CategorySerializer(serializers.ModelSerializer[Category]):
    parent = OrganizationScopedPKField(  # type: ignore[assignment]
        queryset=Category.objects.all(), allow_null=True, required=False
    )
    slug = serializers.SlugField(max_length=160, required=False, allow_blank=True)
    path = serializers.SerializerMethodField()

    class Meta:
        model = Category
        fields = [
            "id", "parent", "name", "name_ar", "slug", "sort_order", "is_active", "path",
            "created_at", "updated_at",
        ]  # fmt: skip
        read_only_fields = ["id", "is_active", "created_at", "updated_at"]

    def get_path(self, obj: Category) -> str:
        return " / ".join([c.name for c in reversed(obj.ancestors())] + [obj.name])

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        org_id = _org(self)
        if self.instance is None and not attrs.get("slug"):
            attrs["slug"] = slugify(attrs.get("name", "")) or "category"
        if attrs.get("slug"):
            attrs["slug"] = attrs["slug"].lower()
            qs = Category.objects.filter(organization_id=org_id, slug=attrs["slug"])
            if self.instance is not None:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError({"slug": "This slug is already in use."})
        elif "slug" in attrs:
            attrs.pop("slug")  # blank on update keeps the current slug
        parent = attrs.get("parent")
        if self.instance is not None and parent is not None:
            node: Category | None = parent
            while node is not None:
                if node.pk == self.instance.pk:
                    raise serializers.ValidationError(
                        {"parent": "A category cannot be placed inside itself."}
                    )
                node = node.parent
        return attrs


class BrandSerializer(serializers.ModelSerializer[Brand]):
    class Meta:
        model = Brand
        fields = ["id", "name", "name_ar", "is_active", "created_at", "updated_at"]
        read_only_fields = ["id", "is_active", "created_at", "updated_at"]

    def validate_name(self, value: str) -> str:
        value = value.strip()
        _conflict(
            Brand.objects.filter(organization_id=_org(self), name__iexact=value),
            self.instance,
            "A brand with this name already exists.",
        )
        return value


class UnitOfMeasureSerializer(serializers.ModelSerializer[UnitOfMeasure]):
    decimal_places = serializers.IntegerField(min_value=0, max_value=4, default=0)

    class Meta:
        model = UnitOfMeasure
        fields = [
            "id", "code", "name", "name_ar", "dimension", "decimal_places", "is_active",
            "created_at", "updated_at",
        ]  # fmt: skip
        read_only_fields = ["id", "is_active", "created_at", "updated_at"]

    def validate_code(self, value: str) -> str:
        value = value.strip()
        _conflict(
            UnitOfMeasure.objects.filter(organization_id=_org(self), code__iexact=value),
            self.instance,
            "A unit with this code already exists.",
        )
        return value


class CategoryViewSet(ArchiveActionsMixin, OrganizationModelViewSet):
    queryset = Category.objects.none()
    serializer_class = CategorySerializer
    action_permissions = crud_permissions(
        "products.view", "catalog.manage", archive="catalog.manage", unarchive="catalog.manage"
    )
    audit_prefix = "category"
    pagination_class = None  # the whole tree is needed to render it

    def get_queryset(self) -> QuerySet[Category]:
        return Category.objects.filter(organization_id=current_org_id(self.request)).select_related(
            "parent__parent__parent"
        )


class BrandViewSet(ArchiveActionsMixin, OrganizationModelViewSet):
    queryset = Brand.objects.none()
    serializer_class = BrandSerializer
    action_permissions = crud_permissions(
        "products.view", "catalog.manage", archive="catalog.manage", unarchive="catalog.manage"
    )
    audit_prefix = "brand"
    pagination_class = None


class UnitOfMeasureViewSet(ArchiveActionsMixin, OrganizationModelViewSet):
    queryset = UnitOfMeasure.objects.none()
    serializer_class = UnitOfMeasureSerializer
    action_permissions = crud_permissions(
        "products.view", "catalog.manage", archive="catalog.manage", unarchive="catalog.manage"
    )
    audit_prefix = "unit"
    pagination_class = None


# --- Variants ----------------------------------------------------------------


class BarcodeSerializer(serializers.ModelSerializer[Barcode]):
    variant = OrganizationScopedPKField(queryset=ProductVariant.objects.all())
    unit = OrganizationScopedPKField(
        queryset=UnitOfMeasure.objects.all(), allow_null=True, required=False
    )
    unit_code = serializers.CharField(source="unit.code", read_only=True, default=None)

    class Meta:
        model = Barcode
        fields = ["id", "variant", "code", "unit", "unit_code", "created_at"]
        read_only_fields = ["id", "created_at"]

    def validate_code(self, value: str) -> str:
        value = value.strip()
        if not value or any(c.isspace() for c in value):
            raise serializers.ValidationError("A barcode cannot contain spaces.")
        _conflict(
            Barcode.objects.filter(organization_id=_org(self), code=value),
            self.instance,
            "This barcode is already assigned to another item.",
        )
        return value

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if (
            self.instance is not None
            and "variant" in attrs
            and attrs["variant"] != self.instance.variant
        ):
            raise serializers.ValidationError({"variant": "A barcode cannot move to another item."})
        variant = attrs.get("variant") or self.instance.variant  # type: ignore[union-attr]
        unit = attrs.get("unit")
        if unit is not None:
            _require_unit_for_product(variant.product, unit)
        return attrs


def _require_unit_for_product(product: Product, unit: UnitOfMeasure) -> None:
    if unit.pk == product.base_unit_id:
        return
    if not UnitConversion.objects.filter(product=product, unit=unit, is_active=True).exists():
        raise serializers.ValidationError(
            {"unit": f"Add a conversion for {unit.code} to this product first."}
        )


class VariantSerializer(serializers.ModelSerializer[ProductVariant]):
    product = OrganizationScopedPKField(queryset=Product.objects.all())
    display_name = serializers.CharField(read_only=True)
    barcodes = BarcodeSerializer(many=True, read_only=True)

    class Meta:
        model = ProductVariant
        fields = [
            "id", "product", "sku", "display_name", "attributes",
            "weight_kg", "length_cm", "width_cm", "height_cm",
            "purchase_price", "standard_cost", "retail_price", "wholesale_price", "minimum_price",
            "is_active", "barcodes", "created_at", "updated_at",
        ]  # fmt: skip
        read_only_fields = ["id", "is_active", "created_at", "updated_at"]

    def get_fields(self) -> dict[str, Any]:
        fields = super().get_fields()
        request = self.context.get("request")
        if request is not None and not can_view_cost(request):
            for name in COST_FIELDS:
                fields.pop(name, None)
        return fields

    def validate_sku(self, value: str) -> str:
        value = value.strip().upper()
        if not value or any(c.isspace() for c in value):
            raise serializers.ValidationError("A SKU cannot be empty or contain spaces.")
        _conflict(
            ProductVariant.objects.filter(organization_id=_org(self), sku__iexact=value),
            self.instance,
            "This SKU is already in use.",
        )
        return value

    def validate_attributes(self, value: Any) -> dict[str, str]:
        if not isinstance(value, dict) or not all(
            isinstance(k, str) and isinstance(v, str | int) for k, v in value.items()
        ):
            raise serializers.ValidationError(
                'Use {"name": "value"} pairs, e.g. {"colour": "Beige"}.'
            )
        return {k.strip(): str(v).strip() for k, v in value.items()}

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if (
            self.instance is not None
            and "product" in attrs
            and attrs["product"] != self.instance.product
        ):
            raise serializers.ValidationError(
                {"product": "A variant cannot move to another product."}
            )
        return attrs


class NestedVariantSerializer(VariantSerializer):
    """A variant created together with its product, plus an optional first barcode."""

    product = None  # type: ignore[assignment]
    barcode = serializers.CharField(write_only=True, required=False, allow_blank=True)

    class Meta(VariantSerializer.Meta):
        fields = [f for f in VariantSerializer.Meta.fields if f != "product"] + ["barcode"]

    def validate_barcode(self, value: str) -> str:
        value = value.strip()
        if value and Barcode.objects.filter(organization_id=_org(self), code=value).exists():
            raise serializers.ValidationError("This barcode is already assigned to another item.")
        return value


# --- Products ----------------------------------------------------------------


class UnitConversionSerializer(serializers.ModelSerializer[UnitConversion]):
    product = OrganizationScopedPKField(queryset=Product.objects.all())
    unit = OrganizationScopedPKField(queryset=UnitOfMeasure.objects.all())
    unit_code = serializers.CharField(source="unit.code", read_only=True)
    base_unit_code = serializers.CharField(source="product.base_unit.code", read_only=True)
    description = serializers.CharField(source="__str__", read_only=True)

    class Meta:
        model = UnitConversion
        fields = [
            "id", "product", "unit", "unit_code", "factor", "base_unit_code", "description",
            "can_sell", "can_purchase", "is_active", "created_at", "updated_at",
        ]  # fmt: skip
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if self.instance is not None:
            # The factor and unit are fixed (ADR-0006): deactivate and add a new conversion.
            for name in ("product", "unit", "factor"):
                if name in attrs and attrs[name] != getattr(self.instance, name):
                    raise serializers.ValidationError({name: FIXED_CONVERSION})
        product = attrs.get("product") or self.instance.product  # type: ignore[union-attr]
        unit = attrs.get("unit") or self.instance.unit  # type: ignore[union-attr]
        if self.instance is None:
            if unit.pk == product.base_unit_id:
                raise serializers.ValidationError({"unit": "The base unit needs no conversion."})
            if attrs.get("factor") is not None and attrs["factor"] <= 0:
                raise serializers.ValidationError(
                    {"factor": "The factor must be greater than zero."}
                )
        becomes_active = attrs.get("is_active", self.instance.is_active if self.instance else True)
        if becomes_active:
            _conflict(
                UnitConversion.objects.filter(product=product, unit=unit, is_active=True),
                self.instance,
                f"{product.name} already has an active conversion for {unit.code}. "
                "Deactivate it first.",
            )
        return attrs


class SpecificationSerializer(serializers.ModelSerializer[ProductSpecification]):
    product = OrganizationScopedPKField(
        queryset=Product.objects.all(), org_lookup="organization_id"
    )

    class Meta:
        model = ProductSpecification
        fields = ["id", "product", "name", "name_ar", "value", "value_ar", "sort_order"]
        read_only_fields = ["id"]


class MediaSerializer(serializers.ModelSerializer[ProductMedia]):
    product = OrganizationScopedPKField(queryset=Product.objects.all())

    class Meta:
        model = ProductMedia
        fields = ["id", "product", "kind", "url", "title", "alt_text", "sort_order"]
        read_only_fields = ["id"]

    def validate_url(self, value: str) -> str:
        if not value.lower().startswith("https://"):
            raise serializers.ValidationError("Use an https:// address.")
        return value


class ProductSerializer(serializers.ModelSerializer[Product]):
    category = OrganizationScopedPKField(
        queryset=Category.objects.all(), allow_null=True, required=False
    )
    brand = OrganizationScopedPKField(queryset=Brand.objects.all(), allow_null=True, required=False)
    base_unit = OrganizationScopedPKField(queryset=UnitOfMeasure.objects.all())
    category_name = serializers.CharField(source="category.name", read_only=True, default=None)
    brand_name = serializers.CharField(source="brand.name", read_only=True, default=None)
    base_unit_code = serializers.CharField(source="base_unit.code", read_only=True)
    variants = NestedVariantSerializer(many=True, required=False)

    class Meta:
        model = Product
        fields = [
            "id", "name", "name_ar", "description", "description_ar",
            "category", "category_name", "brand", "brand_name", "product_type",
            "base_unit", "base_unit_code", "warranty_months", "tracking", "is_active", "variants",
            "sell_online", "slug", "created_at", "updated_at",
        ]  # fmt: skip
        read_only_fields = ["id", "is_active", "created_at", "updated_at"]
        extra_kwargs = {"slug": {"required": False, "allow_blank": True}}

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if self.instance is None:
            variants = attrs.get("variants") or []
            if not variants:
                raise serializers.ValidationError({"variants": "Add at least one variant (SKU)."})
            skus = [v["sku"] for v in variants]
            if len(set(skus)) != len(skus):
                raise serializers.ValidationError({"variants": "Each variant needs its own SKU."})
            codes = [v["barcode"] for v in variants if v.get("barcode")]
            if len(set(codes)) != len(codes):
                raise serializers.ValidationError({"variants": "Each barcode can be used once."})
        else:
            if "variants" in attrs:
                raise serializers.ValidationError(
                    {"variants": "Change variants through /api/v1/variants/."}
                )
            new_base = attrs.get("base_unit")
            if (
                new_base is not None
                and new_base != self.instance.base_unit
                and (
                    self.instance.conversions.exists()
                    or ProductVariant.objects.filter(
                        product=self.instance, price_list_lines__isnull=False
                    ).exists()
                )
            ):
                raise serializers.ValidationError({"base_unit": FIXED_BASE_UNIT})
            changes_stock_rules = (
                "tracking" in attrs and attrs["tracking"] != self.instance.tracking
            ) or (new_base is not None and new_base != self.instance.base_unit)
            if changes_stock_rules and _has_stock_history(self.instance):
                raise serializers.ValidationError(
                    "Tracking and base unit are fixed once the item has stock movements."
                )
        if attrs.get("slug"):
            attrs["slug"] = slugify(attrs["slug"])
            taken = Product.objects.filter(organization_id=_org(self), slug=attrs["slug"])
            if self.instance is not None:
                taken = taken.exclude(pk=self.instance.pk)
            if taken.exists():
                raise serializers.ValidationError({"slug": "This web address is already in use."})
        elif "slug" in attrs:
            attrs.pop("slug")  # blank keeps the current one, or makes one from the name
        return attrs

    def create(self, validated_data: dict[str, Any]) -> Product:
        variants = validated_data.pop("variants")
        with transaction.atomic():
            product = Product.objects.create(**validated_data)
            for data in variants:
                barcode = data.pop("barcode", "")
                variant = ProductVariant.objects.create(
                    product=product, organization_id=product.organization_id, **data
                )
                if barcode:
                    Barcode.objects.create(
                        organization_id=product.organization_id, variant=variant, code=barcode
                    )
        return product


class ProductDetailSerializer(ProductSerializer):
    conversions = UnitConversionSerializer(many=True, read_only=True)
    specifications = SpecificationSerializer(many=True, read_only=True)
    media = MediaSerializer(many=True, read_only=True)
    category_path = serializers.SerializerMethodField()

    class Meta(ProductSerializer.Meta):
        fields = ProductSerializer.Meta.fields + [
            "category_path", "conversions", "specifications", "media",
        ]  # fmt: skip

    def get_category_path(self, obj: Product) -> str | None:
        if obj.category is None:
            return None
        return CategorySerializer().get_path(obj.category)


def _descendant_ids(org_id: Any, root: Any) -> list[Any]:
    children: dict[Any, list[Any]] = {}
    for cid, parent in Category.objects.filter(organization_id=org_id).values_list(
        "id", "parent_id"
    ):
        children.setdefault(parent, []).append(cid)
    found, stack = [], [root]
    while stack:
        node = stack.pop()
        found.append(node)
        stack.extend(children.get(node, []))
    return found


def filter_products(request: Request, qs: QuerySet[Product]) -> QuerySet[Product]:
    """Shared by the product list and the export."""
    params = request.query_params
    org_id = current_org_id(request)
    search = (params.get("search") or "").strip()
    if search:
        qs = qs.filter(
            Q(name__icontains=search)
            | Q(name_ar__icontains=search)
            | Q(variants__sku__icontains=search)
            | Q(variants__barcodes__code=search)
            | Q(brand__name__icontains=search)
        ).distinct()
    category = uuid_param(request, "category")
    if category:
        qs = qs.filter(category_id__in=_descendant_ids(org_id, category))
    brand = uuid_param(request, "brand")
    if brand:
        qs = qs.filter(brand_id=brand)
    product_type = params.get("product_type")
    if product_type:
        qs = qs.filter(product_type=product_type)
    active = params.get("is_active")
    if active in ("true", "false"):
        qs = qs.filter(is_active=active == "true")
    return qs


PRODUCT_FILTERS = [
    OpenApiParameter("search", str, description="Name, Arabic name, SKU, brand or exact barcode"),
    OpenApiParameter("category", str, description="Category id (includes subcategories)"),
    OpenApiParameter("brand", str),
    OpenApiParameter("product_type", str),
    OpenApiParameter("is_active", bool),
]


class ImportRequestSerializer(serializers.Serializer[Any]):
    file = serializers.FileField()
    dry_run = serializers.BooleanField(default=True)


class ImportErrorSerializer(serializers.Serializer[Any]):
    row = serializers.IntegerField()
    column = serializers.CharField()
    message = serializers.CharField()


class ImportReportSerializer(serializers.Serializer[Any]):
    dry_run = serializers.BooleanField()
    saved = serializers.BooleanField()
    rows = serializers.IntegerField()
    created_products = serializers.IntegerField()
    created_variants = serializers.IntegerField()
    updated_variants = serializers.IntegerField()
    errors = ImportErrorSerializer(many=True)  # type: ignore[assignment]


@extend_schema(parameters=PRODUCT_FILTERS)
class ProductViewSet(ArchiveActionsMixin, OrganizationModelViewSet):
    """Products with their variants. Archive instead of deleting."""

    queryset = Product.objects.none()
    action_permissions = crud_permissions(
        "products.view", "products.update",
        create="products.create", archive="products.archive", unarchive="products.archive",
    )  # fmt: skip
    action_permissions["import_file"] = "products.create"
    action_permissions["export_file"] = "products.view"
    organization_wide_actions = OrganizationModelViewSet.organization_wide_actions | {"import_file"}
    audit_prefix = "product"
    parser_classes = [JSONParser, MultiPartParser]

    def get_serializer_class(self) -> Any:
        if self.action == "import_file":
            return ImportRequestSerializer
        return ProductSerializer if self.action == "list" else ProductDetailSerializer

    @extend_schema(
        request={"multipart/form-data": ImportRequestSerializer},
        responses=ImportReportSerializer,
    )
    @action(detail=False, methods=["post"], url_path="import")
    def import_file(self, request: Request) -> Response:
        """Create or update products from CSV/XLSX. All or nothing; ``dry_run`` only validates.

        Needs ``products.create`` and ``products.update`` organization-wide. Cost
        columns need ``products.view_cost``.
        """
        if not has_permission(request.user, "products.update"):
            raise PermissionDenied("Importing needs permission to create and change products.")
        payload = ImportRequestSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        upload = payload.validated_data["file"]
        dry_run = payload.validated_data["dry_run"]
        try:
            rows = importexport.read_rows(upload, upload.name or "")
        except importexport.ImportFileError as exc:
            raise serializers.ValidationError({"file": [str(exc)]}) from exc
        report = importexport.import_products(
            rows, org_id=current_org_id(request), dry_run=dry_run,
            allow_cost=can_view_cost(request),
        )  # fmt: skip
        if report.saved:
            record_event(
                "product.imported", actor=request.user, request=request,
                metadata={**report.as_dict(), "file": upload.name},
            )  # fmt: skip
        return Response(report.as_dict())

    @extend_schema(
        parameters=[*PRODUCT_FILTERS, OpenApiParameter("file_type", str, enum=["csv", "xlsx"])],
        responses={(200, "text/csv"): OpenApiTypes.BINARY},
    )
    @action(detail=False, methods=["get"], url_path="export")
    def export_file(self, request: Request) -> HttpResponse:
        """Download products as CSV or XLSX, using the same filters as the list."""
        file_type = request.query_params.get("file_type", "csv")
        if file_type not in ("csv", "xlsx"):
            raise serializers.ValidationError({"file_type": "Use csv or xlsx."})
        qs = filter_products(
            request, Product.objects.filter(organization_id=current_org_id(request))
        )
        qs = qs.select_related("category", "brand", "base_unit").prefetch_related(
            "variants__barcodes"
        )
        columns, rows = importexport.export_rows(
            qs.order_by("name"), include_cost=can_view_cost(request)
        )
        if file_type == "xlsx":
            body = importexport.to_xlsx(columns, rows)
            content_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        else:
            body = importexport.to_csv(columns, rows)
            content_type = "text/csv; charset=utf-8"
        record_event(
            "product.exported", actor=request.user, request=request,
            metadata={"rows": len(rows), "file_type": file_type},
        )  # fmt: skip
        response = HttpResponse(body, content_type=content_type)
        response["Content-Disposition"] = f'attachment; filename="products.{file_type}"'
        return response

    def get_queryset(self) -> QuerySet[Product]:
        qs = Product.objects.filter(organization_id=current_org_id(self.request))
        qs = qs.select_related("category", "brand", "base_unit").prefetch_related(
            Prefetch("variants", ProductVariant.objects.prefetch_related("barcodes__unit")),
        )
        if self.action != "list":
            qs = qs.prefetch_related(
                "conversions__unit", "conversions__product__base_unit", "specifications", "media"
            )
            return qs
        return filter_products(self.request, qs)


class VariantViewSet(ArchiveActionsMixin, OrganizationModelViewSet):
    queryset = ProductVariant.objects.none()
    serializer_class = VariantSerializer
    action_permissions = crud_permissions(
        "products.view", "products.update",
        create="products.update", archive="products.archive", unarchive="products.archive",
    )  # fmt: skip
    action_permissions["lookup"] = "products.view"
    audit_prefix = "variant"

    def select_related_fields(self) -> list[str]:
        return ["product"]

    def filter_list(self, qs: QuerySet[Any]) -> QuerySet[Any]:
        qs = super().filter_list(qs).prefetch_related("barcodes__unit")
        product = uuid_param(self.request, "product")
        if product:
            qs = qs.filter(product_id=product)
        search = (self.request.query_params.get("search") or "").strip()
        if search:
            qs = qs.filter(Q(sku__icontains=search) | Q(product__name__icontains=search))
        return qs

    @extend_schema(
        parameters=[OpenApiParameter("code", str, required=True, description="Barcode or SKU")],
        responses=VariantSerializer,
    )
    @action(detail=False, methods=["get"])
    def lookup(self, request: Request) -> Response:
        """Resolve a scanned barcode (exact) or a SKU (case-insensitive) to one variant."""
        code = (request.query_params.get("code") or "").strip()
        if not code:
            raise serializers.ValidationError({"code": "Enter a barcode or SKU."})
        org_id = current_org_id(request)
        barcode = (
            Barcode.objects.filter(organization_id=org_id, code=code)
            .select_related("variant__product", "unit")
            .first()
        )
        variant = (
            barcode.variant
            if barcode
            else (
                ProductVariant.objects.filter(organization_id=org_id, sku__iexact=code)
                .select_related("product")
                .first()
            )
        )
        if variant is None:
            raise NotFound("No item has this barcode or SKU.")
        data = dict(self.get_serializer(variant).data)
        data["scanned_unit"] = barcode.unit.code if barcode and barcode.unit else None
        return Response(data)


class _ProductChildViewSet(OrganizationModelViewSet, mixins.DestroyModelMixin):
    """Rows that belong to a product. Filter with ``?product=<id>``."""

    sets_organization = False
    org_lookup = "product__organization_id"
    product_field = "product_id"

    def filter_list(self, qs: QuerySet[Any]) -> QuerySet[Any]:
        product = uuid_param(self.request, "product")
        if product:
            qs = qs.filter(**{self.product_field: product})
        return qs


class BarcodeViewSet(_ProductChildViewSet):
    queryset = Barcode.objects.none()
    serializer_class = BarcodeSerializer
    action_permissions = crud_permissions(
        "products.view", "products.update", destroy="products.update"
    )
    audit_prefix = "barcode"
    org_lookup = "organization_id"
    sets_organization = True
    product_field = "variant__product_id"

    def select_related_fields(self) -> list[str]:
        return ["unit"]

    def filter_list(self, qs: QuerySet[Any]) -> QuerySet[Any]:
        qs = super().filter_list(qs)
        variant = uuid_param(self.request, "variant")
        if variant:
            qs = qs.filter(variant_id=variant)
        return qs


class UnitConversionViewSet(OrganizationModelViewSet):
    """Create and (de)activate conversions. They are never edited or deleted."""

    queryset = UnitConversion.objects.none()
    serializer_class = UnitConversionSerializer
    action_permissions = crud_permissions("products.view", "products.update")
    audit_prefix = "unit_conversion"
    org_lookup = "product__organization_id"
    sets_organization = False

    def select_related_fields(self) -> list[str]:
        return ["unit", "product__base_unit"]

    def filter_list(self, qs: QuerySet[Any]) -> QuerySet[Any]:
        qs = super().filter_list(qs)
        product = uuid_param(self.request, "product")
        if product:
            qs = qs.filter(product_id=product)
        return qs


class SpecificationViewSet(_ProductChildViewSet):
    queryset = ProductSpecification.objects.none()
    serializer_class = SpecificationSerializer
    action_permissions = crud_permissions(
        "products.view", "products.update", destroy="products.update"
    )
    audit_prefix = "product_specification"


class MediaViewSet(_ProductChildViewSet):
    queryset = ProductMedia.objects.none()
    serializer_class = MediaSerializer
    action_permissions = crud_permissions(
        "products.view", "products.update", destroy="products.update"
    )
    audit_prefix = "product_media"


__all__ = [
    "BarcodeViewSet",
    "BrandViewSet",
    "CategoryViewSet",
    "MediaViewSet",
    "ProductViewSet",
    "SpecificationViewSet",
    "UnitConversionViewSet",
    "UnitOfMeasureViewSet",
    "VariantViewSet",
    "can_view_cost",
    "filter_products",
]
