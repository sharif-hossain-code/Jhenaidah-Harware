"""Storefront API under ``/api/v1/shop/`` (public), plus the staff endpoints for online
orders and store settings.

Public endpoints never use the staff session: they authenticate nobody
(``authentication_classes = []``) and read the shopper's account from its own
session key. They expose retail prices and stock labels (in stock, low, out),
never costs, exact quantities or other customers' prices. Unsafe requests need
the CSRF token, signed in or not.
"""

from __future__ import annotations

import hmac
from collections import defaultdict
from decimal import Decimal
from typing import Any

from django.conf import settings
from django.contrib.auth import password_validation
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.db.models import Prefetch, Q, QuerySet
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema, inline_serializer
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.access.permissions import ActionPermission, current_org_id, require_scope
from apps.access.services import has_permission, scoped_branches
from apps.audit.services import record_event
from apps.catalog.models import Category, MediaKind, Product, ProductVariant
from apps.core.serializers import OrganizationScopedPKField, uuid_param
from apps.customers.models import Customer, CustomerType
from apps.organizations.models import Branch, Warehouse
from apps.organizations.numbering import next_number
from apps.payments.models import OnlinePayment, PaymentRefund
from apps.payments.providers import ProviderError
from apps.pricing.services import price_context

from . import recommendations, search, selectors, services
from .models import (
    LANGUAGES,
    Cart,
    FulfilmentMethod,
    OnlineOrder,
    OnlineOrderLine,
    ShopAccount,
    StoreSettings,
)

ACCOUNT_KEY = "shop_account_id"
CART_KEY = "shop_cart_id"
LANG_CODES = LANGUAGES


# --- Session helpers -----------------------------------------------------------------


def current_account(request: Request, store: StoreSettings) -> ShopAccount | None:
    account_id = request.session.get(ACCOUNT_KEY)
    if not account_id:
        return None
    account = (
        ShopAccount.objects.select_related("customer__group")
        .filter(pk=account_id, organization_id=store.organization_id, is_active=True)
        .first()
    )
    if account is None:
        request.session.pop(ACCOUNT_KEY, None)
    return account


def current_cart(
    request: Request, store: StoreSettings, account: ShopAccount | None, *, create: bool = True
) -> Cart | None:
    if account is not None:
        if create:
            cart, _ = Cart.objects.get_or_create(
                account=account, defaults={"organization_id": store.organization_id}
            )
            return cart
        return Cart.objects.filter(account=account).first()
    cart_id = request.session.get(CART_KEY)
    guest: Cart | None = (
        Cart.objects.filter(
            pk=cart_id, organization_id=store.organization_id, account__isnull=True
        ).first()
        if cart_id
        else None
    )
    if guest is None and create:
        guest = Cart.objects.create(organization_id=store.organization_id)
        request.session[CART_KEY] = str(guest.pk)
    return guest


def _sign_in(request: Request, store: StoreSettings, account: ShopAccount) -> None:
    guest_cart = current_cart(request, store, None, create=False)
    request.session.cycle_key()  # a new session id at sign-in (session fixation)
    request.session[ACCOUNT_KEY] = str(account.pk)
    request.session.pop(CART_KEY, None)
    if guest_cart is not None and guest_cart.lines:
        cart = current_cart(request, store, account)
        assert cart is not None
        services.merge_carts(cart, guest_cart)
    ShopAccount.objects.filter(pk=account.pk).update(last_login_at=timezone.now())


@method_decorator(csrf_protect, name="dispatch")
class ShopView(APIView):
    """Base for public storefront endpoints."""

    authentication_classes: list[Any] = []
    permission_classes = [AllowAny]

    def store(self) -> StoreSettings:
        return services.get_store()


class ShopThrottled(ShopView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"


# --- Public catalogue ----------------------------------------------------------------


def _localized(obj: Any, field: str) -> dict[str, str]:
    return {field: getattr(obj, field), f"{field}_ar": getattr(obj, f"{field}_ar", "") or ""}


def _image(product: Product) -> dict[str, str] | None:
    media = [m for m in product.media.all() if m.kind == MediaKind.IMAGE]
    if not media:
        return None
    first = sorted(media, key=lambda m: (m.sort_order, m.created_at))[0]
    return {"url": first.url, "alt": first.alt_text or product.name}


def _unit(unit: Any) -> dict[str, Any]:
    return {
        "id": str(unit.pk),
        "code": unit.code,
        "name": unit.name,
        "name_ar": unit.name_ar,
        "decimal_places": unit.decimal_places,
    }


def _product_card(
    store: StoreSettings, product: Product, prices: dict[Any, Any], stock: dict[Any, str]
) -> dict[str, Any]:
    variants = [v for v in product.variants.all() if v.is_active]
    priced: list[tuple[Any, ProductVariant]] = [
        (prices[v.pk], v) for v in variants if prices.get(v.pk) is not None
    ]
    cheapest = min(priced, key=lambda qv: qv[0].unit_price) if priced else None
    labels = [stock.get(v.pk, "out_of_stock") for v in variants]
    label = (
        "in_stock"
        if "in_stock" in labels
        else "low_stock"
        if "low_stock" in labels
        else "out_of_stock"
    )
    return {
        "slug": product.slug,
        **_localized(product, "name"),
        "brand": product.brand.name if product.brand else None,
        "category": (
            {"slug": product.category.slug, **_localized(product.category, "name")}
            if product.category
            else None
        ),
        "image": _image(product),
        "price": str(cheapest[0].unit_price) if cheapest else None,
        "price_from": len({q.unit_price for q, _ in priced}) > 1,
        "currency": store.organization.currency,
        "unit": _unit(product.base_unit),
        "stock": label,
        "variant_count": len(variants),
        "created_at": product.created_at.isoformat(),
    }


def _price_and_stock(
    store: StoreSettings, products: list[Product]
) -> tuple[dict[Any, Any], dict[Any, str]]:
    variants = [v for p in products for v in p.variants.all() if v.is_active]
    context = price_context(
        store.organization_id,
        store.organization.currency,
        store.pricing_branch,
        [v.pk for v in variants],
    )
    prices = {v.pk: services.shelf_price(store, v, context=context) for v in variants}
    warehouses = services.fulfilment_warehouses(store)
    ids = [v.pk for v in variants]
    free = services.availability(ids, warehouses)
    minimums = services.low_stock_levels(ids, warehouses)
    stock = {
        v.pk: services.stock_label(free.get(v.pk, Decimal(0)), minimums.get(v.pk)) for v in variants
    }
    return prices, stock


def _category_tree(store: StoreSettings) -> list[Category]:
    return list(
        Category.objects.filter(organization_id=store.organization_id, is_active=True).order_by(
            "sort_order", "name"
        )
    )


def _descendants(categories: list[Category], root: Category) -> set[Any]:
    children: dict[Any, list[Category]] = defaultdict(list)
    for c in categories:
        children[c.parent_id].append(c)
    found, stack = {root.pk}, [root]
    while stack:
        for child in children[stack.pop().pk]:
            if child.pk not in found:
                found.add(child.pk)
                stack.append(child)
    return found


def _products_qs(store: StoreSettings) -> QuerySet[Product]:
    return (
        services.online_products(store)
        .select_related("category", "brand", "base_unit")
        .prefetch_related(
            Prefetch(
                "variants",
                ProductVariant.objects.filter(is_active=True).select_related("organization"),
            ),
            "media",
        )
    )


class ShopConfigView(ShopView):
    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request: Request) -> Response:
        store = self.store()
        org = store.organization
        return Response(
            {
                "name": org.name,
                "name_ar": org.name_ar,
                "currency": org.currency,
                "is_open": store.is_open,
                "allow_guest_checkout": store.allow_guest_checkout,
                "delivery": store.delivery_warehouse is not None,
                "delivery_fee": str(store.delivery_fee),
                "free_delivery_over": (
                    str(store.free_delivery_over) if store.free_delivery_over is not None else None
                ),
                "payment_timeout_minutes": store.payment_timeout_minutes,
                "delivery_zones": [_zone(z) for z in services.delivery_zones(store)],
                "pickup_points": [
                    {
                        "id": str(w.pk),
                        **_localized(w, "name"),
                        "address": w.address or (w.branch.address if w.branch else ""),
                        "phone": w.branch.phone if w.branch else "",
                    }
                    for w in services.pickup_points(store)
                ],
                "contact_phone": store.contact_phone,
                "contact_email": store.contact_email,
                "sandbox_payments": settings.PAYMENT_PROVIDER == "sandbox",
            }
        )


def _zone(zone: Any) -> dict[str, Any]:
    """A delivery zone and its public charge rules."""
    return {
        "id": str(zone.pk),
        "code": zone.code,
        **_localized(zone, "name"),
        **_localized(zone, "areas"),
        "base_fee": str(zone.base_fee),
        "free_over": str(zone.free_over) if zone.free_over is not None else None,
        "heavy_over_kg": str(zone.heavy_over_kg) if zone.heavy_over_kg is not None else None,
        "heavy_fee": str(zone.heavy_fee),
    }


def _zone_param(request: Request, store: StoreSettings) -> Any:
    zid = uuid_param(request, "zone")
    if not zid:
        return None
    found = [z for z in services.delivery_zones(store) if z.pk == zid]
    if not found:
        raise serializers.ValidationError({"zone": "Not a delivery zone."})
    return found[0]


class ShopCategoriesView(ShopView):
    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request: Request) -> Response:
        store = self.store()
        categories = _category_tree(store)
        counts: dict[Any, int] = defaultdict(int)
        for category_id in services.online_products(store).values_list("category_id", flat=True):
            counts[category_id] += 1
        by_id = {c.pk: c for c in categories}
        totals = {c.pk: sum(counts[d] for d in _descendants(categories, c)) for c in categories}
        return Response(
            [
                {
                    "slug": c.slug,
                    **_localized(c, "name"),
                    "parent": by_id[c.parent_id].slug if c.parent_id in by_id else None,
                    "product_count": totals[c.pk],
                }
                for c in categories
                if totals[c.pk] > 0
            ]
        )


SORTS = {"relevance", "name", "price_asc", "price_desc", "newest"}
MAX_PRICED = 500


class ShopProductsView(ShopView):
    @extend_schema(
        operation_id="shop_products_list",
        parameters=[
            OpenApiParameter("category", str, description="Category slug (includes subcategories)"),
            OpenApiParameter("brand", str, description="Brand name; several as A|B"),
            OpenApiParameter("min_price", str, description="Lowest unit price"),
            OpenApiParameter("max_price", str, description="Highest unit price"),
            OpenApiParameter("q", str, description="Name, description, SKU or barcode"),
            OpenApiParameter("sort", str, enum=sorted(SORTS)),
            OpenApiParameter("in_stock", bool),
            OpenApiParameter("page", int),
            OpenApiParameter("page_size", int),
        ],
        responses={200: OpenApiTypes.OBJECT},
    )
    def get(self, request: Request) -> Response:
        store = self.store()
        params = request.query_params
        qs = _products_qs(store)
        category = None
        if params.get("category"):
            categories = _category_tree(store)
            category = next((c for c in categories if c.slug == params["category"]), None)
            if category is None:
                raise NotFound("No such category.")
            qs = qs.filter(category_id__in=_descendants(categories, category))
        q = (params.get("q") or "").strip()[:100]
        corrected: str | None = None
        if q:
            base = qs
            qs = base.filter(search.query_filter(q)).distinct()
            if not qs.exists():
                corrected = _corrected_query(store, q)
                if corrected:
                    qs = base.filter(search.query_filter(corrected)).distinct()
        brand_counts: dict[str, int] = defaultdict(int)
        category_counts: dict[str, int] = defaultdict(int)
        category_names: dict[str, dict[str, str]] = {}
        for brand_name, c_slug, c_name, c_name_ar in qs.values_list(
            "brand__name", "category__slug", "category__name", "category__name_ar"
        ):
            if brand_name:
                brand_counts[brand_name] += 1
            if c_slug:
                category_counts[c_slug] += 1
                category_names[c_slug] = {"name": c_name, "name_ar": c_name_ar or ""}
        # Several brands: "A|B" (any of them).
        brands = [b for b in (params.get("brand") or "").split("|") if b][:20]
        if brands:
            qs = qs.filter(brand__name__in=brands)
        products = list(qs.order_by("name")[:MAX_PRICED])
        prices, stock = _price_and_stock(store, products)
        cards = [_product_card(store, p, prices, stock) for p in products]
        if params.get("in_stock") in ("1", "true"):
            cards = [c for c in cards if c["stock"] != "out_of_stock"]
        priced_values = [Decimal(c["price"]) for c in cards if c["price"] is not None]
        price_range = (
            {"min": str(min(priced_values)), "max": str(max(priced_values))}
            if priced_values
            else None
        )
        low, high = _decimal_param(params.get("min_price")), _decimal_param(params.get("max_price"))
        if low is not None or high is not None:
            cards = [
                c
                for c in cards
                if c["price"] is not None
                and (low is None or Decimal(c["price"]) >= low)
                and (high is None or Decimal(c["price"]) <= high)
            ]
        sort = params.get("sort") or ("relevance" if q else "name")
        if sort not in SORTS:
            sort = "name"
        if sort in ("price_asc", "price_desc"):
            priced = [c for c in cards if c["price"] is not None]
            priced.sort(key=lambda c: Decimal(c["price"]), reverse=sort == "price_desc")
            cards = priced + [c for c in cards if c["price"] is None]
        elif sort == "newest":
            cards.sort(key=lambda c: c["created_at"], reverse=True)
        elif sort == "relevance" and q:
            needle = corrected or q
            cards.sort(key=lambda c: search.rank(c["name"], needle))
        try:
            page = max(int(params.get("page", 1)), 1)
            size = min(max(int(params.get("page_size", 24)), 1), 48)
        except ValueError:
            page, size = 1, 24
        start = (page - 1) * size
        return Response(
            {
                "count": len(cards),
                "page": page,
                "page_size": size,
                "results": cards[start : start + size],
                "category": (
                    {"slug": category.slug, **_localized(category, "name")} if category else None
                ),
                "corrected_query": corrected,
                "facets": {
                    "brands": [
                        {"name": name, "count": count}
                        for name, count in sorted(brand_counts.items())
                    ],
                    "categories": [
                        {"slug": slug, **category_names[slug], "count": count}
                        for slug, count in sorted(
                            category_counts.items(), key=lambda kv: (-kv[1], kv[0])
                        )[:12]
                    ],
                    "price": price_range,
                },
            }
        )


def _decimal_param(value: str | None) -> Decimal | None:
    try:
        number = Decimal((value or "").strip())
    except ArithmeticError:
        return None
    return number if number.is_finite() and number >= 0 else None


def _corrected_query(store: StoreSettings, q: str) -> str | None:
    """Correct typos against the words the store's online products actually use."""
    rows = services.online_products(store).values_list(
        "name", "name_ar", "brand__name", "category__name", "category__name_ar"
    )
    return search.correct(q, search.vocabulary(text for row in rows for text in row))


class ShopProductDetailView(ShopView):
    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request: Request, slug: str) -> Response:
        store = self.store()
        product = _products_qs(store).prefetch_related("specifications").filter(slug=slug).first()
        if product is None:
            raise NotFound("This product is not available online.")
        prices, stock = _price_and_stock(store, [product])
        units = services.sellable_units(product)
        variants = []
        for v in product.variants.all():
            unit_prices = []
            for unit in units:
                quote = (
                    prices.get(v.pk)
                    if unit.pk == product.base_unit_id
                    else services.shelf_price(store, v, unit)
                )
                if quote is not None:
                    unit_prices.append(
                        {**_unit(unit), "factor": str(quote.factor), "price": str(quote.unit_price)}
                    )
            variants.append(
                {
                    "id": str(v.pk),
                    "sku": v.sku,
                    "attributes": v.attributes,
                    "stock": stock.get(v.pk, "out_of_stock"),
                    "units": unit_prices,
                }
            )
        categories = _category_tree(store)
        trail: list[dict[str, str]] = []
        by_id = {c.pk: c for c in categories}
        node = by_id.get(product.category_id) if product.category_id else None
        while node is not None:
            trail.insert(0, {"slug": node.slug, **_localized(node, "name")})
            node = by_id.get(node.parent_id) if node.parent_id else None
        return Response(
            {
                **_product_card(store, product, prices, stock),
                **_localized(product, "description"),
                "warranty_months": product.warranty_months,
                "breadcrumbs": trail,
                "specifications": [
                    {**_localized(s, "name"), **_localized(s, "value")}
                    for s in product.specifications.all()
                ],
                "images": [
                    {"url": m.url, "alt": m.alt_text or product.name}
                    for m in sorted(product.media.all(), key=lambda m: m.sort_order)
                    if m.kind == MediaKind.IMAGE
                ],
                "variants": variants,
            }
        )


def _recommended(store: StoreSettings, products: list[Product]) -> dict[str, Any]:
    found = recommendations.recommend(store, products)
    ids = found.bought_together + found.similar
    by_id = {p.pk: p for p in _products_qs(store).filter(pk__in=ids)}
    picked = [by_id[i] for i in ids if i in by_id]
    prices, stock = _price_and_stock(store, picked)
    cards = {p.pk: _product_card(store, p, prices, stock) for p in picked}

    def shelf(group: list[Any]) -> list[dict[str, Any]]:
        # Priced products only; within "similar", items in stock come first.
        return [cards[i] for i in group if i in cards and cards[i]["price"] is not None]

    similar = sorted(shelf(found.similar), key=lambda c: c["stock"] == "out_of_stock")
    return {"bought_together": shelf(found.bought_together), "similar": similar}


class ShopProductRecommendationsView(ShopView):
    """Products to show beside a product: bought together with it, then similar ones.

    Public like the product page. Returns only products sold online, with the same
    public card (shelf price and stock label) as the product list.
    """

    @extend_schema(
        operation_id="shop_product_recommendations", responses={200: OpenApiTypes.OBJECT}
    )
    def get(self, request: Request, slug: str) -> Response:
        store = self.store()
        product = _products_qs(store).filter(slug=slug).first()
        if product is None:
            raise NotFound("This product is not available online.")
        return Response(_recommended(store, [product]))


class ShopRecommendationsView(ShopView):
    """Products to suggest for a set of products, such as the cart's: ``?products=a,b``."""

    @extend_schema(
        operation_id="shop_recommendations",
        parameters=[
            OpenApiParameter(
                "products", str, description="Product slugs, comma separated (20 at most)"
            )
        ],
        responses={200: OpenApiTypes.OBJECT},
    )
    def get(self, request: Request) -> Response:
        store = self.store()
        slugs = [s for s in (request.query_params.get("products") or "").split(",") if s][:20]
        products = list(_products_qs(store).filter(slug__in=slugs)) if slugs else []
        if not products:
            return Response({"bought_together": [], "similar": []})
        return Response(_recommended(store, products))


class ShopSitemapView(ShopView):
    """Slugs and change times for ``sitemap.xml``."""

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request: Request) -> Response:
        store = self.store()
        return Response(
            {
                "products": [
                    {"slug": slug, "updated_at": updated.isoformat()}
                    for slug, updated in services.online_products(store)
                    .order_by("slug")
                    .values_list("slug", "updated_at")
                ],
                "categories": [c.slug for c in _category_tree(store)],
            }
        )


# --- Accounts ------------------------------------------------------------------------


class AccountSerializer(serializers.ModelSerializer[ShopAccount]):
    business_pricing = serializers.SerializerMethodField()

    class Meta:
        model = ShopAccount
        fields = ["id", "email", "name", "phone", "preferred_language", "business_pricing"]
        read_only_fields = ["id", "email", "business_pricing"]

    def get_business_pricing(self, obj: ShopAccount) -> bool:
        return obj.customer.effective_price_type != "retail" or obj.customer.group_id is not None


class ShopRegisterSerializer(serializers.Serializer[Any]):
    name = serializers.CharField(max_length=200)
    email = serializers.EmailField()
    phone = serializers.CharField(max_length=30, required=False, allow_blank=True)
    password = serializers.CharField(trim_whitespace=False, write_only=True)
    preferred_language = serializers.ChoiceField(choices=LANG_CODES, default="en")


class ShopLoginSerializer(serializers.Serializer[Any]):
    email = serializers.EmailField()
    password = serializers.CharField(trim_whitespace=False)


class AccountRegisterView(ShopThrottled):
    @extend_schema(request=ShopRegisterSerializer, responses={201: AccountSerializer})
    def post(self, request: Request) -> Response:
        store = self.store()
        data = ShopRegisterSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        email = v["email"].strip().lower()
        try:
            password_validation.validate_password(v["password"])
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"password": list(exc.messages)}) from exc
        if ShopAccount.objects.filter(
            organization_id=store.organization_id, email__iexact=email
        ).exists():
            raise serializers.ValidationError(
                {"email": "An account with this email already exists. Sign in instead."}
            )
        try:
            with transaction.atomic():
                customer = Customer.objects.create(
                    organization_id=store.organization_id,
                    code=next_number(store.organization_id, "WC"),
                    name=v["name"],
                    phone=v.get("phone", ""),
                    email=email,
                    customer_type=CustomerType.RETAIL,
                )
                account = ShopAccount(
                    organization_id=store.organization_id,
                    customer=customer,
                    email=email,
                    name=v["name"],
                    phone=v.get("phone", ""),
                    preferred_language=v["preferred_language"],
                )
                account.set_password(v["password"])
                account.save()
                record_event(
                    "shop_account.registered",
                    actor_label=email,
                    organization_id=store.organization_id,
                    entity=account,
                    request=request,
                    metadata={"customer": customer.code},
                )
        except IntegrityError as exc:
            raise serializers.ValidationError(
                {"email": "An account with this email already exists. Sign in instead."}
            ) from exc
        _sign_in(request, store, account)
        return Response(AccountSerializer(account).data, status=status.HTTP_201_CREATED)


class AccountLoginView(ShopThrottled):
    @extend_schema(request=ShopLoginSerializer, responses={200: AccountSerializer})
    def post(self, request: Request) -> Response:
        store = self.store()
        data = ShopLoginSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        account = (
            ShopAccount.objects.select_related("customer")
            .filter(
                organization_id=store.organization_id,
                email__iexact=data.validated_data["email"].strip(),
                is_active=True,
            )
            .first()
        )
        password = data.validated_data["password"]
        if account is None:
            ShopAccount(password="!").check_password(password)  # noqa: S106 - same work either way
            ok = False
        else:
            ok = account.check_password(password)
        if not ok or account is None:
            record_event(
                "shop_account.login_failed",
                actor_label=data.validated_data["email"][:100],
                organization_id=store.organization_id,
                request=request,
            )
            raise PermissionDenied("The email or password is not correct.", code="invalid_login")
        _sign_in(request, store, account)
        return Response(AccountSerializer(account).data)


class AccountLogoutView(ShopView):
    @extend_schema(request=None, responses={204: None})
    def post(self, request: Request) -> Response:
        request.session.pop(ACCOUNT_KEY, None)
        request.session.pop(CART_KEY, None)
        request.session.cycle_key()
        return Response(status=status.HTTP_204_NO_CONTENT)


class AccountView(ShopView):
    @extend_schema(responses={200: AccountSerializer, 204: None})
    def get(self, request: Request) -> Response:
        account = current_account(request, self.store())
        if account is None:
            return Response(status=status.HTTP_204_NO_CONTENT)
        return Response(AccountSerializer(account).data)

    @extend_schema(request=AccountSerializer, responses={200: AccountSerializer})
    def patch(self, request: Request) -> Response:
        account = current_account(request, self.store())
        if account is None:
            raise PermissionDenied("Sign in first.", code="not_signed_in")
        serializer = AccountSerializer(account, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


# --- Cart ----------------------------------------------------------------------------


def _line_products(lines: list[services.PricedCartLine]) -> dict[Any, Product]:
    return {
        p.pk: p
        for p in Product.objects.filter(
            pk__in=[ln.variant.product_id for ln in lines if ln.variant]
        ).prefetch_related("media", "conversions__unit")
    }


def _priced_line(p: services.PricedCartLine, product: Product | None) -> dict[str, Any]:
    """One server-priced line, as the cart, buy again and quick order show it."""
    return {
        "variant": p.line.variant_id,
        "unit": p.line.unit_id or (str(p.unit.pk) if p.unit else None),
        "quantity": format(p.line.quantity.normalize(), "f"),
        "sku": p.variant.sku if p.variant else None,
        "slug": product.slug if product else None,
        **(_localized(product, "name") if product else {"name": None, "name_ar": None}),
        "image": _image(product) if product else None,
        "unit_info": _unit(p.unit) if p.unit else None,
        "units": [_unit(u) for u in services.sellable_units(product)] if product else [],
        "unit_price": str(p.quote.unit_price) if p.quote else None,
        "line_total": str(p.quote.line_total) if p.quote else None,
        "stock": p.stock,
        "problem": p.problem,
    }


def cart_payload(
    store: StoreSettings, quote: services.CartQuote, account: Any, method: str | None = None
) -> dict[str, Any]:
    """The priced cart. ``total`` is what checkout will charge for ``method`` (the
    browser sends it back as ``expected_total``); without a method it is null."""
    lines = []
    total = None
    if method == FulfilmentMethod.DELIVERY:
        total = str(quote.subtotal + quote.delivery_fee)
    elif method == FulfilmentMethod.PICKUP:
        total = str(quote.subtotal)
    products = _line_products(quote.lines)
    for p in quote.lines:
        lines.append(_priced_line(p, products.get(p.variant.product_id) if p.variant else None))
    return {
        "lines": lines,
        "subtotal": str(quote.subtotal),
        "delivery_fee": str(quote.delivery_fee) if store.delivery_warehouse else None,
        "free_delivery_over": (
            str(store.free_delivery_over) if store.free_delivery_over is not None else None
        ),
        "total": total,
        "currency": quote.currency,
        "weight_kg": str(quote.weight_kg),
        "problems": quote.problems,
        "item_count": len(lines),
        "signed_in": account is not None,
    }


def _warehouse_param(request: Request, store: StoreSettings) -> list[Warehouse] | None:
    wid = uuid_param(request, "warehouse")
    if not wid:
        if request.query_params.get("method") == FulfilmentMethod.DELIVERY:
            return [store.delivery_warehouse] if store.delivery_warehouse else []
        return None
    found = [w for w in services.pickup_points(store) if w.pk == wid]
    if not found:
        raise serializers.ValidationError({"warehouse": "Not a pickup point."})
    return found


class CartView(ShopView):
    @extend_schema(
        parameters=[
            OpenApiParameter("method", str, enum=["delivery", "pickup"]),
            OpenApiParameter("warehouse", OpenApiTypes.UUID, description="Pickup point"),
            OpenApiParameter("zone", OpenApiTypes.UUID, description="Delivery zone"),
        ],
        responses={200: OpenApiTypes.OBJECT},
    )
    def get(self, request: Request) -> Response:
        store = self.store()
        account = current_account(request, store)
        cart = current_cart(request, store, account, create=False)
        lines = services.stored_lines(cart) if cart else []
        quote = services.price_cart(
            store,
            lines,
            customer=account.customer if account else None,
            warehouses=_warehouse_param(request, store),
            zone=_zone_param(request, store),
        )
        return Response(cart_payload(store, quote, account, request.query_params.get("method")))

    @extend_schema(
        request=inline_serializer(
            "ShopCartInput", {"lines": serializers.ListField(child=serializers.DictField())}
        ),
        responses={200: OpenApiTypes.OBJECT},
    )
    def put(self, request: Request) -> Response:
        store = self.store()
        account = current_account(request, store)
        lines = services.parse_cart_lines(request.data.get("lines", []))
        cart = current_cart(request, store, account)
        assert cart is not None
        services.save_cart(cart, lines)
        quote = services.price_cart(
            store,
            lines,
            customer=account.customer if account else None,
            warehouses=_warehouse_param(request, store),
            zone=_zone_param(request, store),
        )
        return Response(cart_payload(store, quote, account, request.query_params.get("method")))


# --- Returning trade buyers ----------------------------------------------------------


BUY_AGAIN_PRICED = 60  # most recent items priced; the unavailable ones are dropped


class BuyAgainView(ShopView):
    """Items from the signed-in account's paid online orders, at today's prices for
    that account (business pricing included) and with today's stock label."""

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request: Request) -> Response:
        store = self.store()
        account = current_account(request, store)
        if account is None:
            raise PermissionDenied("Sign in to see what you bought before.", code="not_signed_in")
        past = selectors.buy_again(store, account)[:BUY_AGAIN_PRICED]
        quote = services.price_cart(
            store,
            [services.CartLine(i.variant_id, i.unit_id, i.last_quantity) for i in past],
            customer=account.customer,
        )
        products = _line_products(quote.lines)
        results = []
        for item, p in zip(past, quote.lines, strict=True):
            if p.problem in ("unavailable", "invalid_unit") or p.variant is None:
                continue  # no longer sold online
            results.append(
                {
                    **_priced_line(p, products.get(p.variant.product_id)),
                    "last_ordered_at": item.last_ordered_at.isoformat(),
                    "times_ordered": item.times_ordered,
                }
            )
        return Response(
            {
                "results": results[: selectors.BUY_AGAIN_LIMIT],
                "currency": quote.currency,
            }
        )


class QuickOrderCheckView(ShopView):
    """Check typed or pasted lines of code (SKU or barcode), quantity and optional unit
    code. Nothing is added to the cart here; each line says whether it can be."""

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "quick_order"

    @extend_schema(
        request=inline_serializer(
            "ShopQuickOrderInput", {"lines": serializers.ListField(child=serializers.DictField())}
        ),
        responses={200: OpenApiTypes.OBJECT},
    )
    def post(self, request: Request) -> Response:
        store = self.store()
        account = current_account(request, store)
        raw = request.data.get("lines") if isinstance(request.data, dict) else None
        if not isinstance(raw, list) or not all(isinstance(item, dict) for item in raw):
            raise services.ShopError("Send the lines as a list.", "invalid_lines")
        if not raw:
            raise services.ShopError("Enter at least one line.", "invalid_lines")
        if len(raw) > selectors.QUICK_ORDER_MAX_LINES:
            raise services.ShopError(
                f"Enter at most {selectors.QUICK_ORDER_MAX_LINES} lines at a time.",
                "too_many_lines",
            )
        lines = selectors.resolve_quick_lines(store, raw)
        ready = [ln for ln in lines if not ln.error]
        quote = services.price_cart(
            store,
            [
                services.CartLine(str(ln.variant.pk), str(ln.unit.pk), ln.quantity)
                for ln in ready
                if ln.variant is not None and ln.unit is not None and ln.quantity is not None
            ],
            customer=account.customer if account else None,
        )
        priced = dict(zip((ln.row for ln in ready), quote.lines, strict=True))
        products = _line_products(quote.lines)
        results = []
        for ln in lines:
            row: dict[str, Any] = {
                "row": ln.row,
                "code": ln.code,
                "quantity_text": ln.quantity_text,
                "unit_code": ln.unit_code,
                "error": ln.error,
                "item": None,
            }
            p = priced.get(ln.row)
            if p is not None:
                # Not enough stock is a warning: the line can still go to the cart,
                # which flags it again before checkout.
                if p.problem and p.problem != "insufficient_stock":
                    row["error"] = p.problem
                product = products.get(p.variant.product_id) if p.variant else None
                row["item"] = _priced_line(p, product)
            elif ln.variant is not None and ln.error in ("invalid_quantity", "invalid_unit"):
                product = ln.variant.product
                row["item"] = {
                    "variant": str(ln.variant.pk),
                    "sku": ln.variant.sku,
                    "slug": product.slug,
                    **_localized(product, "name"),
                    "unit_info": _unit(ln.unit) if ln.unit else None,
                    "units": [_unit(u) for u in services.sellable_units(product)],
                }
            results.append(row)
        return Response(
            {
                "lines": results,
                "ok_count": sum(1 for r in results if not r["error"]),
                "currency": quote.currency,
                "signed_in": account is not None,
            }
        )


# --- Checkout and the customer's orders ----------------------------------------------


class AddressSerializer(serializers.Serializer[Any]):
    area = serializers.CharField(max_length=100, required=False, allow_blank=True)
    street = serializers.CharField(max_length=150, required=False, allow_blank=True)
    building = serializers.CharField(max_length=60, required=False, allow_blank=True)
    details = serializers.CharField(max_length=300, required=False, allow_blank=True)


class CheckoutSerializer(serializers.Serializer[Any]):
    idempotency_key = serializers.CharField(max_length=64)
    fulfilment_method = serializers.ChoiceField(choices=FulfilmentMethod.choices)
    pickup_warehouse = serializers.UUIDField(required=False, allow_null=True)
    delivery_zone = serializers.UUIDField(required=False, allow_null=True)
    contact_name = serializers.CharField(max_length=200)
    contact_email = serializers.EmailField()
    contact_phone = serializers.CharField(max_length=30)
    delivery_address = AddressSerializer(required=False)
    note = serializers.CharField(max_length=300, required=False, allow_blank=True)
    language = serializers.ChoiceField(choices=LANG_CODES, default="en")
    expected_total = serializers.DecimalField(max_digits=14, decimal_places=2)


class CustomerOrderLineSerializer(serializers.ModelSerializer[OnlineOrderLine]):
    sku = serializers.CharField(source="variant.sku")
    slug = serializers.CharField(source="variant.product.slug")
    name = serializers.CharField(source="variant.product.name")
    name_ar = serializers.CharField(source="variant.product.name_ar")
    unit_code = serializers.CharField(source="unit.code")
    unit_name_ar = serializers.CharField(source="unit.name_ar")

    class Meta:
        model = OnlineOrderLine
        fields = [
            "line_no",
            "sku",
            "slug",
            "name",
            "name_ar",
            "unit_code",
            "unit_name_ar",
            "quantity",
            "unit_price",
            "line_total",
        ]
        read_only_fields = fields


class CustomerOrderSerializer(serializers.ModelSerializer[OnlineOrder]):
    status_label = serializers.CharField(source="get_status_display")
    payment_status_label = serializers.CharField(source="get_payment_status_display")
    fulfilment_status_label = serializers.CharField(source="get_fulfilment_status_display")
    warehouse = serializers.SerializerMethodField()
    lines = CustomerOrderLineSerializer(many=True)
    payments = serializers.SerializerMethodField()
    refunds = serializers.SerializerMethodField()
    can_pay = serializers.SerializerMethodField()
    can_cancel = serializers.SerializerMethodField()
    key = serializers.CharField(source="access_token")
    delivery_zone = serializers.SerializerMethodField()
    deliveries = serializers.SerializerMethodField()

    class Meta:
        model = OnlineOrder
        fields = [
            "number",
            "key",
            "status",
            "status_label",
            "payment_status",
            "payment_status_label",
            "fulfilment_status",
            "fulfilment_status_label",
            "fulfilment_method",
            "warehouse",
            "contact_name",
            "contact_email",
            "contact_phone",
            "delivery_address",
            "note",
            "language",
            "currency",
            "subtotal",
            "delivery_fee",
            "total",
            "paid_total",
            "refunded_total",
            "lines",
            "payments",
            "refunds",
            "delivery_zone",
            "deliveries",
            "can_pay",
            "can_cancel",
            "created_at",
            "expires_at",
            "confirmed_at",
            "ready_at",
            "fulfilled_at",
            "cancelled_at",
        ]
        read_only_fields = fields

    def get_warehouse(self, obj: OnlineOrder) -> dict[str, str]:
        w = obj.warehouse
        return {
            **_localized(w, "name"),
            "address": w.address or (w.branch.address if w.branch else ""),
            "phone": w.branch.phone if w.branch else "",
        }

    def get_payments(self, obj: OnlineOrder) -> list[dict[str, Any]]:
        return [
            {
                "status": p.status,
                "amount": str(p.amount),
                "created_at": p.created_at.isoformat(),
                "failure_reason": p.failure_reason,
            }
            for p in obj.payments.all()
        ]

    def get_refunds(self, obj: OnlineOrder) -> list[dict[str, Any]]:
        return [
            {
                "status": r.status,
                "amount": str(r.amount),
                "created_at": r.created_at.isoformat(),
                "completed_at": r.completed_at.isoformat() if r.completed_at else None,
            }
            for r in obj.refunds.all()
        ]

    def get_delivery_zone(self, obj: OnlineOrder) -> dict[str, str] | None:
        z = obj.delivery_zone
        return {"code": z.code, **_localized(z, "name")} if z else None

    def get_deliveries(self, obj: OnlineOrder) -> list[dict[str, Any]]:
        """What the customer may know: no driver phone once delivered, no proof files."""
        from apps.delivery.models import DeliveryStatus

        result = []
        for d in obj.deliveries.all():
            if d.status == DeliveryStatus.CANCELLED:
                continue
            proof = getattr(d, "proof", None)
            on_road = d.status == DeliveryStatus.OUT_FOR_DELIVERY
            result.append(
                {
                    "number": d.number,
                    "status": d.status,
                    "status_label": d.get_status_display(),
                    "scheduled_date": d.scheduled_date.isoformat() if d.scheduled_date else None,
                    "slot": d.slot or None,
                    "dispatched_at": d.dispatched_at.isoformat() if d.dispatched_at else None,
                    "delivered_at": d.delivered_at.isoformat() if d.delivered_at else None,
                    "failure_reason": d.failure_reason or None,
                    "recipient_name": proof.recipient_name if proof else None,
                    "driver_name": d.driver.name if on_road and d.driver else None,
                    "driver_phone": d.driver.phone if on_road and d.driver else None,
                    "lines": [
                        {
                            "line_no": ln.order_line.line_no,
                            "quantity": str(ln.quantity),
                            "delivered_quantity": str(ln.delivered_quantity),
                        }
                        for ln in d.lines.all()
                    ],
                }
            )
        return result

    def get_can_pay(self, obj: OnlineOrder) -> bool:
        return obj.is_open_for_payment and obj.expires_at > timezone.now()

    def get_can_cancel(self, obj: OnlineOrder) -> bool:
        return obj.is_open_for_payment


def _orders_qs() -> QuerySet[OnlineOrder]:
    from apps.delivery.models import Delivery, DeliveryLine, PickList

    return OnlineOrder.objects.select_related(
        "warehouse__branch", "delivery_zone"
    ).prefetch_related(
        Prefetch("lines", OnlineOrderLine.objects.select_related("variant__product", "unit")),
        Prefetch(
            "deliveries",
            Delivery.objects.select_related("driver", "vehicle", "proof")
            .prefetch_related(Prefetch("lines", DeliveryLine.objects.select_related("order_line")))
            .order_by("created_at"),
        ),
        Prefetch("pick_lists", PickList.objects.order_by("created_at")),
        Prefetch("payments", OnlinePayment.objects.order_by("created_at")),
        Prefetch(
            "refunds", PaymentRefund.objects.select_related("requested_by").order_by("created_at")
        ),
    )


def _return_url(order: OnlineOrder) -> str:
    return (
        f"{settings.FRONTEND_URL}/{order.language}/orders/{order.number}?key={order.access_token}"
    )


def _checkout_url(order: OnlineOrder) -> tuple[str | None, str | None]:
    from apps.payments.services import start_payment

    try:
        return start_payment(order, return_url=_return_url(order)).checkout_url, None
    except ProviderError as exc:
        return None, str(exc.detail)


class CheckoutView(ShopView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "checkout"

    @extend_schema(request=CheckoutSerializer, responses={201: OpenApiTypes.OBJECT})
    def post(self, request: Request) -> Response:
        store = self.store()
        account = current_account(request, store)
        data = CheckoutSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        pickup = None
        if v.get("pickup_warehouse"):
            pickup = Warehouse.objects.filter(
                pk=v["pickup_warehouse"], organization_id=store.organization_id
            ).first()
        zone = None
        if v.get("delivery_zone") and v["fulfilment_method"] == FulfilmentMethod.DELIVERY:
            zone = next(
                (z for z in services.delivery_zones(store) if z.pk == v["delivery_zone"]), None
            )
            if zone is None:
                raise serializers.ValidationError({"delivery_zone": "Not a delivery zone."})
        address = {k: str(val).strip() for k, val in (v.get("delivery_address") or {}).items()}
        cart = current_cart(request, store, account)
        assert cart is not None
        order, created = services.place_order(
            store=store,
            cart=cart,
            account=account,
            data=services.CheckoutInput(
                fulfilment_method=v["fulfilment_method"],
                pickup_warehouse=pickup,
                delivery_zone=zone,
                contact_name=v["contact_name"].strip(),
                contact_email=v["contact_email"].strip(),
                contact_phone=v["contact_phone"].strip(),
                delivery_address=address,
                note=v.get("note", "").strip(),
                language=v["language"],
                expected_total=v["expected_total"],
                idempotency_key=v["idempotency_key"],
            ),
            request=request,
        )
        url, error = _checkout_url(order) if order.is_open_for_payment else (None, None)
        # Lets a guest open their order pages for the rest of this session.
        orders = set(request.session.get("shop_orders", []))
        orders.add(order.number)
        request.session["shop_orders"] = sorted(orders)[-20:]
        order = _orders_qs().get(pk=order.pk)
        return Response(
            {
                "order": CustomerOrderSerializer(order).data,
                "checkout_url": url,
                "payment_error": error,
            },
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


def _customer_order(request: Request, store: StoreSettings, number: str) -> OnlineOrder:
    """The order if the caller may see it: their account's order, or the secret key
    from the confirmation link. Anything else is 404, so numbers cannot be probed."""
    order = _orders_qs().filter(organization_id=store.organization_id, number=number).first()
    if order is None:
        raise NotFound("Order not found.")
    account = current_account(request, store)
    key = request.query_params.get("key") or ""
    if account is not None and order.account_id == account.pk:
        return order
    if key and hmac.compare_digest(key, order.access_token):
        return order
    raise NotFound("Order not found.")


class CustomerOrdersView(ShopView):
    @extend_schema(responses={200: CustomerOrderSerializer(many=True)})
    def get(self, request: Request) -> Response:
        store = self.store()
        account = current_account(request, store)
        if account is None:
            raise PermissionDenied("Sign in to see your orders.", code="not_signed_in")
        orders = _orders_qs().filter(account=account).order_by("-created_at")[:100]
        return Response(CustomerOrderSerializer(orders, many=True).data)


KEY_PARAM = OpenApiParameter("key", str, description="Secret key from the order link")


class CustomerOrderView(ShopView):
    @extend_schema(parameters=[KEY_PARAM], responses={200: CustomerOrderSerializer})
    def get(self, request: Request, number: str) -> Response:
        store = self.store()
        order = services.expire_if_due(_customer_order(request, store, number))
        return Response(CustomerOrderSerializer(_orders_qs().get(pk=order.pk)).data)


class CustomerOrderPayView(ShopView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "checkout"

    @extend_schema(parameters=[KEY_PARAM], request=None, responses={200: OpenApiTypes.OBJECT})
    def post(self, request: Request, number: str) -> Response:
        store = self.store()
        order = _customer_order(request, store, number)
        url, error = _checkout_url(order)
        if url is None:
            raise ProviderError(error)
        return Response({"checkout_url": url})


class CustomerOrderCancelView(ShopView):
    @extend_schema(parameters=[KEY_PARAM], request=None, responses={200: CustomerOrderSerializer})
    def post(self, request: Request, number: str) -> Response:
        store = self.store()
        order = _customer_order(request, store, number)
        services.cancel_order(
            order, reason="Cancelled by the customer", by_customer=True, request=request
        )
        return Response(CustomerOrderSerializer(_orders_qs().get(pk=order.pk)).data)


class TrackSerializer(serializers.Serializer[Any]):
    number = serializers.CharField(max_length=40)
    email = serializers.EmailField()


class TrackOrderView(ShopThrottled):
    """Find an order by its number and the email it was placed with."""

    @extend_schema(
        request=TrackSerializer,
        responses={
            200: inline_serializer(
                "TrackedOrder", {"number": serializers.CharField(), "key": serializers.CharField()}
            )
        },
    )
    def post(self, request: Request) -> Response:
        store = self.store()
        data = TrackSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        order = services.find_for_tracking(
            store, data.validated_data["number"], data.validated_data["email"]
        )
        if order is None:
            raise NotFound("No order matches that number and email.")
        return Response({"number": order.number, "key": order.access_token})


# --- Staff: online orders ------------------------------------------------------------


def _staff_name(user: Any) -> str | None:
    return None if user is None else (user.get_full_name() or user.get_username())


class StaffOrderLineSerializer(CustomerOrderLineSerializer):
    class Meta(CustomerOrderLineSerializer.Meta):
        fields = [
            *CustomerOrderLineSerializer.Meta.fields,
            "id",
            "base_quantity",
            "picked_quantity",
            "delivered_quantity",
            "allocations",
        ]
        read_only_fields = fields


class StaffOrderSerializer(CustomerOrderSerializer):
    lines = StaffOrderLineSerializer(many=True)
    branch_code = serializers.CharField(source="branch.code")
    warehouse_code = serializers.CharField(source="warehouse.code")
    warehouse_id = serializers.UUIDField(source="warehouse.pk")
    warehouse_branch = serializers.UUIDField(source="warehouse.branch_id", allow_null=True)
    account_email = serializers.CharField(source="account.email", allow_null=True)
    customer_code = serializers.CharField(source="customer.code", allow_null=True)
    fulfilled_by = serializers.SerializerMethodField()
    cancelled_by = serializers.SerializerMethodField()
    notifications = serializers.SerializerMethodField()
    pick_lists = serializers.SerializerMethodField()
    ready_to_ship = serializers.SerializerMethodField()

    class Meta(CustomerOrderSerializer.Meta):
        fields = [
            "id",
            *[f for f in CustomerOrderSerializer.Meta.fields if f != "key"],
            "branch",
            "branch_code",
            "warehouse_code",
            "warehouse_id",
            "warehouse_branch",
            "account_email",
            "customer_code",
            "price_type",
            "fulfilled_by",
            "cancelled_by",
            "cancel_reason",
            "notifications",
            "weight_kg",
            "pick_lists",
            "ready_to_ship",
        ]
        read_only_fields = fields

    def get_fulfilled_by(self, obj: OnlineOrder) -> str | None:
        return _staff_name(obj.fulfilled_by)

    def get_cancelled_by(self, obj: OnlineOrder) -> str | None:
        return _staff_name(obj.cancelled_by)

    def get_payments(self, obj: OnlineOrder) -> list[dict[str, Any]]:
        return [
            {
                "id": str(p.pk),
                "provider": p.provider,
                "provider_reference": p.provider_reference,
                "status": p.status,
                "amount": str(p.amount),
                "refunded_amount": str(p.refunded_amount),
                "applied_to_order": p.applied_to_order,
                "failure_reason": p.failure_reason,
                "created_at": p.created_at.isoformat(),
                "succeeded_at": p.succeeded_at.isoformat() if p.succeeded_at else None,
            }
            for p in obj.payments.all()
        ]

    def get_refunds(self, obj: OnlineOrder) -> list[dict[str, Any]]:
        return [
            {
                "id": str(r.pk),
                "status": r.status,
                "amount": str(r.amount),
                "reason": r.reason,
                "provider_reference": r.provider_reference,
                "failure_reason": r.failure_reason,
                "requested_by": _staff_name(r.requested_by) or "automatic",
                "created_at": r.created_at.isoformat(),
                "completed_at": r.completed_at.isoformat() if r.completed_at else None,
            }
            for r in obj.refunds.all()
        ]

    def get_deliveries(self, obj: OnlineOrder) -> list[dict[str, Any]]:
        return [
            {
                "id": str(d.pk),
                "number": d.number,
                "status": d.status,
                "status_label": d.get_status_display(),
                "scheduled_date": d.scheduled_date.isoformat() if d.scheduled_date else None,
                "slot": d.slot or None,
                "driver": d.driver.name if d.driver else None,
                "vehicle": d.vehicle.plate_number if d.vehicle else None,
                "attempts": d.attempts,
                "delivered_at": d.delivered_at.isoformat() if d.delivered_at else None,
            }
            for d in obj.deliveries.all()
        ]

    def get_pick_lists(self, obj: OnlineOrder) -> list[dict[str, Any]]:
        return [
            {
                "id": str(p.pk),
                "number": p.number,
                "status": p.status,
                "status_label": p.get_status_display(),
                "created_at": p.created_at.isoformat(),
                "picked_at": p.picked_at.isoformat() if p.picked_at else None,
            }
            for p in obj.pick_lists.all()
        ]

    def get_ready_to_ship(self, obj: OnlineOrder) -> dict[str, str]:
        """Per order line id: picked and not yet on a delivery, in base units."""
        from apps.delivery.models import OPEN_DELIVERY_STATUSES

        planned: dict[Any, Decimal] = {}
        for d in obj.deliveries.all():
            if d.status in OPEN_DELIVERY_STATUSES:
                for ln in d.lines.all():
                    planned[ln.order_line_id] = (
                        planned.get(ln.order_line_id, Decimal(0)) + ln.quantity
                    )
        return {
            str(line.pk): str(
                line.picked_quantity - line.delivered_quantity - planned.get(line.pk, Decimal(0))
            )
            for line in obj.lines.all()
        }

    def get_notifications(self, obj: OnlineOrder) -> list[dict[str, Any]]:
        return [
            {"kind": n.kind, "status": n.status, "recipient": n.recipient, "error": n.error}
            for n in obj.notifications.all()
        ]


class StaffOrderListSerializer(serializers.ModelSerializer[OnlineOrder]):
    status_label = serializers.CharField(source="get_status_display")
    payment_status_label = serializers.CharField(source="get_payment_status_display")
    fulfilment_status_label = serializers.CharField(source="get_fulfilment_status_display")
    branch_code = serializers.CharField(source="branch.code")
    warehouse_code = serializers.CharField(source="warehouse.code")

    class Meta:
        model = OnlineOrder
        fields = [
            "id",
            "number",
            "status",
            "status_label",
            "payment_status",
            "payment_status_label",
            "fulfilment_status",
            "fulfilment_status_label",
            "fulfilment_method",
            "branch_code",
            "warehouse_code",
            "contact_name",
            "contact_phone",
            "total",
            "currency",
            "created_at",
        ]
        read_only_fields = fields


class RefundInputSerializer(serializers.Serializer[Any]):
    idempotency_key = serializers.CharField(max_length=64)
    reason = serializers.CharField(max_length=200)


class ReasonSerializer(serializers.Serializer[Any]):
    reason = serializers.CharField(max_length=200)


@extend_schema(
    parameters=[
        OpenApiParameter("status", str),
        OpenApiParameter("payment_status", str),
        OpenApiParameter("fulfilment_status", str),
        OpenApiParameter("branch", OpenApiTypes.UUID),
        OpenApiParameter("search", str, description="Order number, name, phone or email"),
    ]
)
class OnlineOrderViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet[OnlineOrder]
):
    permission_classes = [IsAuthenticated, ActionPermission]
    action_permissions = {
        "list": "sales.view",
        "retrieve": "sales.view",
        "ready": "orders.fulfil",
        "hand_over": "orders.fulfil",
        "cancel": "sales.cancel",
        "refund": "sales.refund",
    }
    serializer_class = StaffOrderSerializer
    queryset = OnlineOrder.objects.none()

    def get_serializer_class(self) -> Any:
        return StaffOrderListSerializer if self.action == "list" else StaffOrderSerializer

    def get_queryset(self) -> QuerySet[OnlineOrder]:
        qs = _orders_qs().filter(
            organization_id=current_org_id(self.request),
            branch_id__in=scoped_branches(self.request.user, "sales.view").values("id"),
        )
        qs = qs.select_related(
            "branch", "account", "customer", "fulfilled_by", "cancelled_by"
        ).prefetch_related("notifications")
        if self.action != "list":
            return qs
        params = self.request.query_params
        for name in ("status", "payment_status", "fulfilment_status"):
            if params.get(name):
                qs = qs.filter(**{f"{name}__in": params[name].split(",")})
        branch = uuid_param(self.request, "branch")
        if branch:
            qs = qs.filter(branch_id=branch)
        search = (params.get("search") or "").strip()
        if search:
            qs = qs.filter(
                Q(number__icontains=search)
                | Q(contact_name__icontains=search)
                | Q(contact_phone__icontains=search)
                | Q(contact_email__icontains=search)
            )
        return qs.order_by("-created_at")

    def _order(self, code: str) -> OnlineOrder:
        order = self.get_object()
        require_scope(self.request.user, code, branch=order.branch)
        return order

    def _fresh(self, order: OnlineOrder) -> Response:
        return Response(StaffOrderSerializer(self.get_queryset().get(pk=order.pk)).data)

    @extend_schema(request=None, responses={200: StaffOrderSerializer})
    @action(detail=True, methods=["post"])
    def ready(self, request: Request, pk: str | None = None) -> Response:
        order = services.mark_ready(
            self._order("orders.fulfil"), user=request.user, request=request
        )
        return self._fresh(order)

    @extend_schema(request=None, responses={200: StaffOrderSerializer})
    @action(detail=True, methods=["post"], url_path="hand-over")
    def hand_over(self, request: Request, pk: str | None = None) -> Response:
        order = services.hand_over(self._order("orders.fulfil"), user=request.user, request=request)
        return self._fresh(order)

    @extend_schema(request=ReasonSerializer, responses={200: StaffOrderSerializer})
    @action(detail=True, methods=["post"])
    def cancel(self, request: Request, pk: str | None = None) -> Response:
        data = ReasonSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        order = services.cancel_order(
            self._order("sales.cancel"),
            user=request.user,
            reason=data.validated_data["reason"],
            request=request,
        )
        return self._fresh(order)

    @extend_schema(request=RefundInputSerializer, responses={200: StaffOrderSerializer})
    @action(detail=True, methods=["post"])
    def refund(self, request: Request, pk: str | None = None) -> Response:
        from apps.payments.services import request_refund

        data = RefundInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        order = self._order("sales.refund")
        request_refund(
            order=order,
            user=request.user,
            reason=data.validated_data["reason"],
            idempotency_key=data.validated_data["idempotency_key"],
            request=request,
        )
        return self._fresh(order)


# --- Staff: store settings -----------------------------------------------------------


class StoreSettingsSerializer(serializers.ModelSerializer[StoreSettings]):
    pricing_branch = OrganizationScopedPKField(queryset=Branch.objects.all())
    delivery_warehouse = OrganizationScopedPKField(
        queryset=Warehouse.objects.all(), allow_null=True, required=False
    )
    pickup_warehouses = OrganizationScopedPKField(
        queryset=Warehouse.objects.all(), many=True, required=False
    )

    class Meta:
        model = StoreSettings
        fields = [
            "is_open",
            "pricing_branch",
            "delivery_warehouse",
            "pickup_warehouses",
            "delivery_fee",
            "free_delivery_over",
            "allow_guest_checkout",
            "payment_timeout_minutes",
            "contact_phone",
            "contact_email",
        ]

    def validate_delivery_fee(self, value: Decimal) -> Decimal:
        if value < 0:
            raise serializers.ValidationError("Cannot be negative.")
        return value

    def validate_payment_timeout_minutes(self, value: int) -> int:
        if not (5 <= value <= 24 * 60):
            raise serializers.ValidationError("Between 5 minutes and 24 hours.")
        return value


class StoreSettingsView(APIView):
    permission_classes = [IsAuthenticated, ActionPermission]
    action_permissions = {"get": "ecommerce.manage", "put": "ecommerce.manage"}
    serializer_class = StoreSettingsSerializer

    def _check(self, request: Request) -> Any:
        if not has_permission(request.user, "ecommerce.manage"):
            raise PermissionDenied("Store settings need an organization-wide grant.")
        return current_org_id(request)

    @extend_schema(responses={200: StoreSettingsSerializer})
    def get(self, request: Request) -> Response:
        org_id = self._check(request)
        store = StoreSettings.objects.filter(organization_id=org_id).first()
        if store is None:
            raise NotFound("The online store is not set up yet.")
        return Response(StoreSettingsSerializer(store, context={"request": request}).data)

    @extend_schema(request=StoreSettingsSerializer, responses={200: StoreSettingsSerializer})
    def put(self, request: Request) -> Response:
        org_id = self._check(request)
        store = StoreSettings.objects.filter(organization_id=org_id).first()
        serializer = StoreSettingsSerializer(store, data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        before = StoreSettingsSerializer(store, context={"request": request}).data if store else {}
        store = serializer.save(organization_id=org_id)
        record_event(
            "store_settings.updated",
            actor=request.user,
            entity=store,
            request=request,
            metadata={"before": _plain(before), "after": _plain(serializer.data)},
        )
        return Response(StoreSettingsSerializer(store, context={"request": request}).data)


def _plain(data: Any) -> Any:
    return {
        k: [str(x) for x in v] if isinstance(v, list) else str(v) for k, v in dict(data).items()
    }
