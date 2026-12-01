from django.urls import URLPattern, URLResolver, include, path
from rest_framework.routers import DefaultRouter

from apps.access.api import PermissionViewSet, RoleViewSet, UserRoleAssignmentViewSet
from apps.accounts import auth_api
from apps.accounts.api import UserViewSet
from apps.audit.api import AuditEventViewSet
from apps.catalog.api import (
    BarcodeViewSet,
    BrandViewSet,
    CategoryViewSet,
    MediaViewSet,
    ProductViewSet,
    SpecificationViewSet,
    UnitConversionViewSet,
    UnitOfMeasureViewSet,
    VariantViewSet,
)
from apps.customers.api import CustomerGroupViewSet, CustomerViewSet
from apps.inventory.api import (
    LotViewSet,
    ReorderRuleViewSet,
    ReservationViewSet,
    SerialNumberViewSet,
    StockAdjustmentViewSet,
    StockBalanceViewSet,
    StockLevelViewSet,
    StockMovementViewSet,
    StocktakeViewSet,
    StockTransferViewSet,
    ValuationView,
)
from apps.organizations.api import (
    BranchViewSet,
    OrganizationView,
    StockLocationViewSet,
    WarehouseViewSet,
)
from apps.pos.api import ApprovalView, RegisterSessionViewSet, RegisterViewSet
from apps.pricing.api import PriceListLineViewSet, PriceListViewSet, QuoteView
from apps.purchasing.api import (
    GoodsReceiptViewSet,
    PurchaseOrderViewSet,
    PurchaseRequestViewSet,
    PurchasingPolicyView,
    SupplierInvoiceViewSet,
    SupplierReturnViewSet,
)
from apps.sales.api import SaleReturnViewSet, SaleViewSet
from apps.suppliers.api import SupplierContactViewSet, SupplierProductViewSet, SupplierViewSet

router = DefaultRouter(trailing_slash=True)
router.include_root_view = False
router.register("branches", BranchViewSet, basename="branch")
router.register("warehouses", WarehouseViewSet, basename="warehouse")
router.register("stock-locations", StockLocationViewSet, basename="stock-location")
router.register("permissions", PermissionViewSet, basename="permission")
router.register("roles", RoleViewSet, basename="role")
router.register("users", UserViewSet, basename="user")
router.register("audit-events", AuditEventViewSet, basename="audit-event")
# Phase 2: catalogue, customers, suppliers and pricing
router.register("categories", CategoryViewSet, basename="category")
router.register("brands", BrandViewSet, basename="brand")
router.register("units", UnitOfMeasureViewSet, basename="unit")
router.register("products", ProductViewSet, basename="product")
router.register("variants", VariantViewSet, basename="variant")
router.register("barcodes", BarcodeViewSet, basename="barcode")
router.register("unit-conversions", UnitConversionViewSet, basename="unit-conversion")
router.register("product-specifications", SpecificationViewSet, basename="product-specification")
router.register("product-media", MediaViewSet, basename="product-media")
router.register("customer-groups", CustomerGroupViewSet, basename="customer-group")
router.register("customers", CustomerViewSet, basename="customer")
router.register("suppliers", SupplierViewSet, basename="supplier")
router.register("supplier-products", SupplierProductViewSet, basename="supplier-product")
router.register("price-lists", PriceListViewSet, basename="price-list")
router.register("price-list-lines", PriceListLineViewSet, basename="price-list-line")
router.register("supplier-contacts", SupplierContactViewSet, basename="supplier-contact")
# Phase 3: inventory and purchasing
router.register("stock-balances", StockBalanceViewSet, basename="stock-balance")
router.register("stock-levels", StockLevelViewSet, basename="stock-level")
router.register("stock-movements", StockMovementViewSet, basename="stock-movement")
router.register("stock-reservations", ReservationViewSet, basename="stock-reservation")
router.register("reorder-rules", ReorderRuleViewSet, basename="reorder-rule")
router.register("lots", LotViewSet, basename="lot")
router.register("serial-numbers", SerialNumberViewSet, basename="serial-number")
router.register("stock-transfers", StockTransferViewSet, basename="stock-transfer")
router.register("stock-adjustments", StockAdjustmentViewSet, basename="stock-adjustment")
router.register("stocktakes", StocktakeViewSet, basename="stocktake")
router.register("purchase-requests", PurchaseRequestViewSet, basename="purchase-request")
router.register("purchase-orders", PurchaseOrderViewSet, basename="purchase-order")
router.register("goods-receipts", GoodsReceiptViewSet, basename="goods-receipt")
router.register("supplier-invoices", SupplierInvoiceViewSet, basename="supplier-invoice")
router.register("supplier-returns", SupplierReturnViewSet, basename="supplier-return")
# Phase 4
router.register("registers", RegisterViewSet, basename="register")
router.register("register-sessions", RegisterSessionViewSet, basename="register-session")
router.register("sales", SaleViewSet, basename="sale")
router.register("sale-returns", SaleReturnViewSet, basename="sale-return")

assignment_list = UserRoleAssignmentViewSet.as_view({"get": "list", "post": "create"})
assignment_detail = UserRoleAssignmentViewSet.as_view({"delete": "destroy"})

auth_patterns = [
    path("csrf/", auth_api.CsrfView.as_view(), name="auth-csrf"),
    path("login/", auth_api.LoginView.as_view(), name="auth-login"),
    path("logout/", auth_api.LogoutView.as_view(), name="auth-logout"),
    path("me/", auth_api.MeView.as_view(), name="auth-me"),
    path("password/change/", auth_api.PasswordChangeView.as_view(), name="auth-password-change"),
    path(
        "password/reset/", auth_api.PasswordResetRequestView.as_view(), name="auth-password-reset"
    ),
    path(
        "password/reset/confirm/",
        auth_api.PasswordResetConfirmView.as_view(),
        name="auth-password-reset-confirm",
    ),
]

urlpatterns: list[URLPattern | URLResolver] = [
    path("auth/", include(auth_patterns)),
    path("organization/", OrganizationView.as_view(), name="organization"),
    path("pricing/quote/", QuoteView.as_view(), name="pricing-quote"),
    path("stock-valuation/", ValuationView.as_view(), name="stock-valuation"),
    path("purchasing-policy/", PurchasingPolicyView.as_view(), name="purchasing-policy"),
    path("pos/approvals/", ApprovalView.as_view(), name="pos-approval"),
    path(
        "users/<uuid:user_pk>/role-assignments/",
        assignment_list,
        name="user-role-assignment-list",
    ),
    path(
        "users/<uuid:user_pk>/role-assignments/<uuid:pk>/",
        assignment_detail,
        name="user-role-assignment-detail",
    ),
    *router.urls,
]
