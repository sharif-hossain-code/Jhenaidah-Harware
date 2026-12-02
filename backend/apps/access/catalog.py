"""Permission keys and default roles.

This module is the single place where permission keys are defined. Add a key
here when a phase introduces the feature it protects, then run
``manage.py seed_access``. Keys for modules that are not built yet are included
so that roles can be configured ahead of time; they protect nothing until the
corresponding endpoints exist.
"""

PERMISSIONS: dict[str, str] = {
    # Organization structure and administration (Phase 1)
    "organization.view": "View organization settings",
    "organization.manage": "Change organization settings",
    "branches.view": "View branches",
    "branches.manage": "Create and change branches",
    "warehouses.view": "View warehouses and stock locations",
    "warehouses.manage": "Create and change warehouses and stock locations",
    "users.view": "View staff users",
    "users.manage": "Create, change and deactivate staff users and their role assignments",
    "roles.view": "View roles and permissions",
    "roles.manage": "Create and change roles",
    "audit.view": "View the audit log",
    # Catalogue (Phase 2)
    "products.view": "View products",
    "products.create": "Create products",
    "products.update": "Change products",
    "products.archive": "Archive products",
    "products.view_cost": "See purchase prices and costs",
    "catalog.manage": "Manage categories, brands and units of measure",
    "pricing.view": "View price lists",
    "pricing.manage": "Create and change price lists and prices",
    "pricing.override_minimum": "Sell below a product's minimum price",
    "customers.view": "View customers and customer groups",
    "customers.manage": "Create and change customers, groups, contacts and addresses; "
    "log customer communication",
    # Credit (Phase 8)
    "customers.credit": "Set customers' credit limits, payment terms and credit holds",
    "customers.credit_override": "Confirm sales orders beyond a customer's credit, with a reason",
    "suppliers.view": "View suppliers",
    "suppliers.manage": "Create and change suppliers and supplier product references",
    # Inventory (Phase 3)
    "inventory.view": "View stock, movements and stock documents",
    "inventory.receive": "Receive transferred stock",
    "inventory.adjust": "Raise stock adjustments",
    "inventory.transfer": "Create, dispatch and cancel stock transfers",
    "inventory.approve": "Approve transfers and adjustments, post stocktakes, reverse movements",
    "inventory.reserve": "Reserve and release stock",
    "inventory.stocktake": "Start and count stocktakes",
    # Purchasing (Phase 3)
    "purchasing.view": "View purchase requests, orders, receipts, invoices and returns",
    "purchasing.create": "Create purchase requests and orders",
    "purchasing.approve": "Approve purchase requests, orders and invoice differences",
    "purchasing.receive": "Receive goods against purchase orders",
    "purchasing.invoice": "Record supplier invoices",
    "purchasing.return": "Return goods to suppliers",
    # Sales (Phase 4)
    "sales.view": "View sales, receipts and returns",
    "sales.create": "Create sales",
    "sales.discount": "Give discounts",
    "sales.cancel": "Cancel sales",
    "sales.refund": "Refund sales",
    "sales.approve": "Approve quotations priced below what their maker may give (Phase 8)",
    # POS (Phase 4)
    "pos.open_register": "Open a register",
    "pos.close_register": "Close a register",
    "pos.cash_adjustment": "Record cash in/out",
    "pos.manage": "Create and change registers",
    # Online store (Phase 5). Online orders are viewed with sales.view, cancelled with
    # sales.cancel and refunded with sales.refund.
    "orders.fulfil": "Prepare online orders and hand them over; invoice sales orders on account",
    "ecommerce.manage": "Change online store settings and choose what is sold online",
    # Fulfilment and delivery (Phase 6). Pick lists and deliveries are scoped to the
    # warehouse that fulfils them.
    "deliveries.view": "View pick lists, deliveries, proof of delivery and delivery reports",
    "deliveries.pick": "Pick stock for orders",
    "deliveries.dispatch": "Schedule, assign, dispatch, reschedule and cancel deliveries",
    "deliveries.deliver": "Record delivery outcomes and proof of delivery for assigned deliveries",
    "deliveries.manage": "Manage delivery zones, drivers and vehicles",
    # Accounting (Phase 7)
    "accounting.view": "View journals, ledgers and financial reports",
    "accounting.post_journal": "Post and reverse manual journals; retry automatic postings",
    "accounting.lock_period": "Close, reopen and lock accounting periods; post into closed ones",
    "accounting.manage": "Manage the chart of accounts, posting mappings, fiscal years and "
    "cash and bank accounts",
    "accounting.record_payment": "Record supplier payments, customer receipts and expenses, "
    "and reconcile bank statements",
    # Warranty (Phase 9)
    "warranty.view": "View warranty policies and claims",
    "warranty.claim": "Take in warranty claims, record inspections and complete repairs "
    "and replacements",
    "warranty.approve": "Decide warranty claims: repair, replace or reject",
    "warranty.policy": "Create warranty policies and choose which products they cover",
    # Employees (Phase 9)
    "employees.view": "View employees in the branches where it is held",
    "employees.manage": "Add and edit employees, see personal details, move them between "
    "branches and decide leave",
    "attendance.view": "View shifts, attendance and leave",
    "attendance.manage": "Plan shifts, record attendance and ask for leave",
    "payroll.view": "View pay terms and payroll records",
    "payroll.manage": "Set pay terms and pay components, and calculate payroll records",
    "payroll.approve": "Approve a month's payroll record calculated by someone else",
    # Reports
    "reports.view": "View reports",
    "reports.export": "Export reports",
}

ALL = list(PERMISSIONS)


def _module(prefix: str) -> list[str]:
    return [code for code in PERMISSIONS if code.startswith(prefix + ".")]


VIEW_STRUCTURE = ["organization.view", "branches.view", "warehouses.view"]

# Default roles from section 4.1. Organizations may edit permissions afterwards;
# the seed command only adds missing roles and never overwrites edits.
DEFAULT_ROLES: dict[str, tuple[str, list[str]]] = {
    "Super Admin": ("Unrestricted administration", ALL),
    "Business Owner": ("Business overview, approvals, finance and reporting", ALL),
    "General Manager": (
        "Cross-branch operations and approvals",
        [c for c in ALL if c not in ("roles.manage", "organization.manage")],
    ),
    "Branch Manager": (
        "Branch sales, staff, stock and branch reports",
        VIEW_STRUCTURE
        + ["products.view", "pricing.view", "customers.view", "inventory.view"]
        + ["inventory.transfer", "inventory.receive", "inventory.reserve", "inventory.approve"]
        + ["purchasing.view", "suppliers.view"]
        + _module("sales")
        + _module("pos")
        + ["orders.fulfil", "reports.view", "customers.credit_override"]
        + _module("deliveries")
        + ["warranty.view", "warranty.claim", "warranty.approve"]
        + ["employees.view", "attendance.view", "attendance.manage"],
    ),
    "Inventory Manager": (
        "Stock visibility, adjustments, transfers and stocktakes",
        VIEW_STRUCTURE
        + ["warehouses.manage", "products.view", "products.view_cost", "suppliers.view"]
        + ["purchasing.view", "reports.view", "reports.export"]
        + _module("inventory")
        + ["deliveries.view"],
    ),
    "Warehouse Supervisor": (
        "Receiving, picking, dispatch and stock movement",
        VIEW_STRUCTURE
        + ["products.view", "inventory.view", "inventory.receive", "inventory.transfer"]
        + ["inventory.adjust", "inventory.stocktake", "inventory.reserve"]
        + ["purchasing.view", "purchasing.receive", "suppliers.view"]
        + ["deliveries.view", "deliveries.pick", "deliveries.dispatch", "deliveries.deliver"],
    ),
    "Procurement Officer": (
        "Suppliers, purchase requests and purchase orders",
        VIEW_STRUCTURE
        + ["products.view", "products.view_cost", "inventory.view", "purchasing.view"]
        + ["purchasing.create", "purchasing.return"]
        + _module("suppliers"),
    ),
    "Accountant": (
        "Journals, payments, receivables, payables and reports",
        VIEW_STRUCTURE
        + ["products.view", "products.view_cost", "pricing.view", "customers.view"]
        + ["suppliers.view", "inventory.view", "purchasing.view", "purchasing.invoice"]
        + ["sales.view", "customers.credit"]
        + _module("accounting")
        + _module("reports")
        + ["employees.view", "payroll.view", "payroll.manage"],
    ),
    "Cashier": (
        "POS, register sessions, receipts and permitted refunds",
        ["products.view", "customers.view", "inventory.view", "sales.view", "sales.create"]
        + ["pos.open_register", "pos.close_register", "orders.fulfil"]
        + ["warranty.view", "warranty.claim"],
    ),
    "Salesperson": (
        "Quotations, customer accounts and sales",
        ["products.view", "pricing.view", "inventory.view", "sales.view", "sales.create"]
        + ["customers.view", "customers.manage", "warranty.view", "warranty.claim"],
    ),
    "HR Manager": (
        "Employee records, attendance and leave records",
        VIEW_STRUCTURE + ["users.view"] + _module("employees") + _module("attendance"),
    ),
    "Delivery Staff": (
        "Assigned deliveries and proof of delivery",
        ["products.view", "deliveries.deliver"],
    ),
}
