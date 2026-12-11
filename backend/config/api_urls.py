from django.urls import URLPattern, URLResolver, include, path
from rest_framework.routers import DefaultRouter

from apps.access.api import PermissionViewSet, RoleViewSet, UserRoleAssignmentViewSet
from apps.accounting import api as acc_api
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
from apps.customers import api as cust_api
from apps.customers.api import CustomerGroupViewSet, CustomerViewSet
from apps.delivery import api as delivery_api
from apps.employees import api as hr_api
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
from apps.orders import api as orders_api
from apps.organizations.api import (
    BranchViewSet,
    OrganizationView,
    StockLocationViewSet,
    WarehouseViewSet,
)
from apps.payments.api import SandboxCompleteView, SandboxPaymentView, WebhookView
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
from apps.reporting import api as reporting_api
from apps.returns import api as returns_api
from apps.sales.api import SaleReturnViewSet, SaleViewSet
from apps.shop import api as shop_api
from apps.suppliers.api import SupplierContactViewSet, SupplierProductViewSet, SupplierViewSet
from apps.warranty import api as warranty_api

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
router.register("customer-contacts", cust_api.ContactViewSet, basename="customer-contact")
router.register("customer-addresses", cust_api.AddressViewSet, basename="customer-address")
router.register(
    "customer-communications", cust_api.CommunicationViewSet, basename="customer-communication"
)
router.register("quotations", orders_api.QuotationViewSet, basename="quotation")
router.register("sales-orders", orders_api.SalesOrderViewSet, basename="sales-order")
router.register("sales-invoices", orders_api.SalesInvoiceViewSet, basename="sales-invoice")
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
# Phase 9: returns of online orders
router.register("return-requests", returns_api.ReturnRequestViewSet, basename="return-request")
router.register("warranty-policies", warranty_api.WarrantyPolicyViewSet, basename="warranty-policy")
router.register("warranty-claims", warranty_api.WarrantyClaimViewSet, basename="warranty-claim")
router.register("departments", hr_api.DepartmentViewSet, basename="department")
router.register("employees", hr_api.EmployeeViewSet, basename="employee")
router.register("shifts", hr_api.ShiftViewSet, basename="shift")
router.register("attendance", hr_api.AttendanceViewSet, basename="attendance")
router.register("leave-types", hr_api.LeaveTypeViewSet, basename="leave-type")
router.register("leave-requests", hr_api.LeaveRequestViewSet, basename="leave-request")
router.register("pay-components", hr_api.PayComponentViewSet, basename="pay-component")
router.register("payroll-runs", hr_api.PayrollRunViewSet, basename="payroll-run")
router.register("reports", reporting_api.ReportViewSet, basename="report")
router.register("dashboards", reporting_api.DashboardViewSet, basename="dashboard")
router.register("online-orders", shop_api.OnlineOrderViewSet, basename="online-order")
# Phase 6: fulfilment and delivery
router.register("delivery-zones", delivery_api.DeliveryZoneViewSet, basename="delivery-zone")
router.register("drivers", delivery_api.DriverViewSet, basename="driver")
router.register("vehicles", delivery_api.VehicleViewSet, basename="vehicle")
router.register("pick-lists", delivery_api.PickListViewSet, basename="pick-list")
router.register("deliveries", delivery_api.DeliveryViewSet, basename="delivery")
# Accounting (Phase 7)
router.register("accounting/accounts", acc_api.AccountViewSet, basename="account")
router.register("accounting/mappings", acc_api.MappingViewSet, basename="account-mapping")
router.register("accounting/fiscal-years", acc_api.FiscalYearViewSet, basename="fiscal-year")
router.register("accounting/periods", acc_api.PeriodViewSet, basename="period")
router.register("accounting/journals", acc_api.JournalViewSet, basename="journal")
router.register("accounting/events", acc_api.PostingEventViewSet, basename="posting-event")
router.register("accounting/cash-bank-accounts", acc_api.CashBankViewSet, basename="cash-bank")
router.register("accounting/expenses", acc_api.ExpenseViewSet, basename="expense")
router.register("accounting/payments", acc_api.PartnerPaymentViewSet, basename="partner-payment")
router.register(
    "accounting/statement-lines", acc_api.StatementLineViewSet, basename="statement-line"
)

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

shop_patterns = [
    path("config/", shop_api.ShopConfigView.as_view(), name="shop-config"),
    path("categories/", shop_api.ShopCategoriesView.as_view(), name="shop-categories"),
    path("products/", shop_api.ShopProductsView.as_view(), name="shop-products"),
    path("products/<slug:slug>/", shop_api.ShopProductDetailView.as_view(), name="shop-product"),
    path(
        "products/<slug:slug>/recommendations/",
        shop_api.ShopProductRecommendationsView.as_view(),
        name="shop-product-recommendations",
    ),
    path(
        "recommendations/", shop_api.ShopRecommendationsView.as_view(), name="shop-recommendations"
    ),
    path("sitemap/", shop_api.ShopSitemapView.as_view(), name="shop-sitemap"),
    path("account/", shop_api.AccountView.as_view(), name="shop-account"),
    path("account/register/", shop_api.AccountRegisterView.as_view(), name="shop-register"),
    path("account/login/", shop_api.AccountLoginView.as_view(), name="shop-login"),
    path("account/logout/", shop_api.AccountLogoutView.as_view(), name="shop-logout"),
    path("cart/", shop_api.CartView.as_view(), name="shop-cart"),
    path("checkout/", shop_api.CheckoutView.as_view(), name="shop-checkout"),
    path("buy-again/", shop_api.BuyAgainView.as_view(), name="shop-buy-again"),
    path(
        "quick-order/check/",
        shop_api.QuickOrderCheckView.as_view(),
        name="shop-quick-order-check",
    ),
    path("orders/", shop_api.CustomerOrdersView.as_view(), name="shop-orders"),
    path("orders/track/", shop_api.TrackOrderView.as_view(), name="shop-track"),
    path("orders/<str:number>/", shop_api.CustomerOrderView.as_view(), name="shop-order"),
    path(
        "orders/<str:number>/pay/", shop_api.CustomerOrderPayView.as_view(), name="shop-order-pay"
    ),
    path(
        "orders/<str:number>/cancel/",
        shop_api.CustomerOrderCancelView.as_view(),
        name="shop-order-cancel",
    ),
]

payment_patterns = [
    path("webhooks/<str:provider>/", WebhookView.as_view(), name="payment-webhook"),
    path("sandbox/<str:reference>/", SandboxPaymentView.as_view(), name="payment-sandbox"),
    path(
        "sandbox/<str:reference>/complete/",
        SandboxCompleteView.as_view(),
        name="payment-sandbox-complete",
    ),
]

urlpatterns: list[URLPattern | URLResolver] = [
    path("auth/", include(auth_patterns)),
    path("shop/", include(shop_patterns)),
    path("payments/", include(payment_patterns)),
    path("store-settings/", shop_api.StoreSettingsView.as_view(), name="store-settings"),
    path("return-policy/", returns_api.ReturnPolicyView.as_view(), name="return-policy"),
    path("organization/", OrganizationView.as_view(), name="organization"),
    path(
        "delivery-dashboard/",
        delivery_api.DeliveryDashboardView.as_view(),
        name="delivery-dashboard",
    ),
    path("delivery-report/", delivery_api.DeliveryReportView.as_view(), name="delivery-report"),
    path("accounting/overview/", acc_api.OverviewView.as_view(), name="accounting-overview"),
    path(
        "accounting/bank-reconciliation/",
        acc_api.BankReconciliationView.as_view(),
        name="bank-reconciliation",
    ),
    path("accounting/open-items/", acc_api.OpenItemsView.as_view(), name="open-items"),
    path(
        "accounting/reports/trial-balance/",
        acc_api.TrialBalanceView.as_view(),
        name="trial-balance",
    ),
    path(
        "accounting/reports/general-ledger/",
        acc_api.GeneralLedgerView.as_view(),
        name="general-ledger",
    ),
    path(
        "accounting/reports/profit-and-loss/",
        acc_api.ProfitAndLossView.as_view(),
        name="profit-and-loss",
    ),
    path(
        "accounting/reports/balance-sheet/",
        acc_api.BalanceSheetView.as_view(),
        name="balance-sheet",
    ),
    path("accounting/reports/ageing/", acc_api.AgeingView.as_view(), name="ageing"),
    path(
        "accounting/reports/statement/",
        acc_api.PartnerStatementView.as_view(),
        name="partner-statement",
    ),
    path(
        "accounting/reports/inventory-reconciliation/",
        acc_api.InventoryReconciliationView.as_view(),
        name="inventory-reconciliation",
    ),
    path(
        "accounting/reports/source-reconciliation/",
        acc_api.SourceReconciliationView.as_view(),
        name="source-reconciliation",
    ),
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
