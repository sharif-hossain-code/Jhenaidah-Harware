"""Create a sample organization, branches, warehouses, users, products, customers,
prices, opening stock and an open purchase order for local development.

Refuses to run unless DEBUG is on. Passwords come from --password (or
DEV_SEED_PASSWORD) so none are hard-coded.

    python manage.py seed_dev_data --password 'choose-a-dev-password'
"""

import os
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db import transaction

from apps.access.models import Role, RoleAssignment, ScopeType
from apps.accounting.sample_data import seed_sample_accounting
from apps.accounts.models import User
from apps.catalog.sample_data import seed_sample_catalog
from apps.customers.sample_data import seed_sample_customers
from apps.delivery.sample_data import seed_sample_delivery
from apps.employees.sample_data import seed_sample_hr
from apps.inventory.sample_data import seed_sample_stock
from apps.organizations.models import Branch, Organization, StockLocation, Warehouse
from apps.pos.models import Register
from apps.shop.sample_data import BUSINESS_EMAIL, seed_sample_store

from .seed_access import ensure_default_roles, sync_permissions

BRANCHES = [
    ("DOH", "Doha Showroom", "صالة عرض الدوحة"),
    ("IND", "Industrial Area", "المنطقة الصناعية"),
]
WAREHOUSES = [
    ("WH-DOH", "Doha Store Room", "DOH"),
    ("WH-IND", "Industrial Area Yard", "IND"),
    ("WH-CEN", "Central Warehouse", None),
]
REGISTERS = [
    ("DOH-1", "Doha till 1", "DOH", "WH-DOH"),
    ("DOH-2", "Doha till 2", "DOH", "WH-DOH"),
    ("IND-1", "Industrial till 1", "IND", "WH-IND"),
]
USERS = [
    # username, first name, role, scope, branch/warehouse code
    ("owner", "Business Owner", "Business Owner", ScopeType.ORGANIZATION, None),
    ("doha.manager", "Doha Manager", "Branch Manager", ScopeType.BRANCH, "DOH"),
    ("doha.cashier", "Doha Cashier", "Cashier", ScopeType.BRANCH, "DOH"),
    ("doha.sales", "Doha Salesperson", "Salesperson", ScopeType.BRANCH, "DOH"),
    ("ind.manager", "Industrial Manager", "Branch Manager", ScopeType.BRANCH, "IND"),
    ("central.store", "Central Storekeeper", "Warehouse Supervisor", ScopeType.WAREHOUSE, "WH-CEN"),
    ("stock.manager", "Stock Manager", "Inventory Manager", ScopeType.ORGANIZATION, None),
    ("buyer", "Procurement Officer", "Procurement Officer", ScopeType.ORGANIZATION, None),
    ("driver1", "Rashid Khan", "Delivery Staff", ScopeType.BRANCH, "DOH"),
    ("accountant", "Accountant", "Accountant", ScopeType.ORGANIZATION, None),
    ("hr.manager", "HR Manager", "HR Manager", ScopeType.ORGANIZATION, None),
]


# Sample details printed on till receipts (editable per branch under Branches).
RECEIPT_DETAILS = {
    "email": "info@example.com",
    "phone": "+974 4400 0000",
    "receipt_footer": "Keep this receipt for any refund or exchange within 7 days "
    "(terms and conditions apply). Thank you.",
    "receipt_footer_ar": "احتفظ بالإيصال للإرجاع أو الاستبدال خلال 7 أيام "
    "(تطبق الشروط والأحكام). شكراً.",
}


class Command(BaseCommand):
    help = "Seed development data (DEBUG only)."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--password", default=os.environ.get("DEV_SEED_PASSWORD"))

    @transaction.atomic
    def handle(self, *args: Any, **options: Any) -> None:
        if not settings.DEBUG:
            raise CommandError("seed_dev_data only runs with DEBUG=true.")
        password = options["password"]
        if not password:
            raise CommandError("Pass --password or set DEV_SEED_PASSWORD.")

        sync_permissions()
        org, _ = Organization.objects.get_or_create(
            slug="jhenaidah",
            defaults={
                "name": "Jhenaidah Building Materials & Hardware",
                "name_ar": "جهينيداه لمواد البناء والأدوات",
            },  # fmt: skip
        )
        ensure_default_roles(org)
        branches = {}
        for code, name, name_ar in BRANCHES:
            branches[code], _ = Branch.objects.get_or_create(
                organization=org,
                code=code,
                defaults={"name": name, "name_ar": name_ar, **RECEIPT_DETAILS},
            )
        warehouses = {}
        for code, name, branch_code in WAREHOUSES:
            warehouses[code], _ = Warehouse.objects.get_or_create(
                organization=org,
                code=code,
                defaults={"name": name, "branch": branches.get(branch_code or "")},
            )
            for loc in ("RECV", "A-01", "A-02"):
                StockLocation.objects.get_or_create(
                    warehouse=warehouses[code], code=loc, defaults={"name": loc}
                )
        for username, first_name, role_name, scope, target in USERS:
            user, created = User.objects.get_or_create(
                username=username,
                defaults={
                    "organization": org,
                    "first_name": first_name,
                    "email": f"{username}@example.com",
                },  # fmt: skip
            )
            if created:
                user.set_password(password)
                user.save()
            RoleAssignment.objects.get_or_create(
                user=user,
                role=Role.objects.get(organization=org, name=role_name),
                scope_type=scope,
                branch=branches.get(target or "") if scope == ScopeType.BRANCH else None,
                warehouse=warehouses.get(target or "") if scope == ScopeType.WAREHOUSE else None,
            )
        seed_sample_catalog(org, branches)
        seed_sample_customers(org)
        seed_sample_stock(org, warehouses, User.objects.get(username="owner"))
        for code, name, branch, warehouse in REGISTERS:
            Register.objects.get_or_create(
                organization=org, code=code,
                defaults={"name": name, "branch": branches[branch],
                          "warehouse": warehouses[warehouse]},
            )  # fmt: skip
        seed_sample_store(org, branches, warehouses, password)
        seed_sample_delivery(
            org, branches, {u.username: u for u in User.objects.filter(username="driver1")}
        )
        seed_sample_accounting(org, User.objects.get(username="accountant"))
        seed_sample_hr(
            org,
            branches,
            {u.username: u for u in User.objects.filter(organization=org)},
            User.objects.get(username="hr.manager"),
        )
        self.stdout.write(self.style.SUCCESS(
            "Seeded organization 'jhenaidah' with users: " + ", ".join(u[0] for u in USERS)
            + f"; online store with shop account {BUSINESS_EMAIL}; delivery zones, drivers"
            + " and vehicles; chart of accounts and this year's periods; retail, wholesale and"
            + " contractor customers with credit terms; employees, leave types and sample pay"
        ))  # fmt: skip
