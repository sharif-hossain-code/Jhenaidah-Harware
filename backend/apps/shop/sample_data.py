"""Sample online store for development: store settings, every suitable product sold
online, and a business shop account for the contractor customer."""

from decimal import Decimal
from typing import Any

from apps.catalog.models import Product, ProductType, Tracking
from apps.customers.models import Customer

from .models import ShopAccount, StoreSettings

BUSINESS_EMAIL = "alnoor@example.com"


def seed_sample_store(
    org: Any, branches: dict[str, Any], warehouses: dict[str, Any], password: str
) -> None:
    store, created = StoreSettings.objects.get_or_create(
        organization=org,
        defaults={
            "pricing_branch": branches["DOH"],
            "delivery_warehouse": warehouses["WH-CEN"],
            "delivery_fee": Decimal("30.00"),
            "free_delivery_over": Decimal("1000.00"),
            "contact_phone": "+974 4400 0000",
            "contact_email": "shop@example.com",
        },
    )
    if created:
        store.pickup_warehouses.set([warehouses["WH-DOH"], warehouses["WH-IND"]])
    Product.objects.filter(
        organization=org, is_active=True, product_type=ProductType.STOCKED
    ).exclude(tracking=Tracking.SERIAL).update(sell_online=True)
    customer = Customer.objects.filter(organization=org, code="C-0001").first()
    if customer is not None and not ShopAccount.objects.filter(customer=customer).exists():
        account = ShopAccount(
            organization=org,
            customer=customer,
            email=BUSINESS_EMAIL,
            name=customer.name,
            phone=customer.phone,
        )
        account.set_password(password)
        account.save()
