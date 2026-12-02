"""Development sample customers for Phase 8: a contractor on 30-day terms, a wholesale
trade account and a retail customer who pays at the till. Idempotent."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .models import (
    AddressKind,
    Customer,
    CustomerAddress,
    CustomerContact,
    CustomerGroup,
    CustomerType,
    PriceType,
)


def seed_sample_customers(org: Any) -> None:
    al_noor = Customer.objects.filter(organization=org, code="C-0001").first()
    if al_noor is not None and not al_noor.credit_limit:
        al_noor.credit_limit = Decimal("50000")
        al_noor.payment_terms_days = 30
        al_noor.email = al_noor.email or "accounts@alnoor.example"
        al_noor.commercial_registration = "CR-145522"
        al_noor.save()
        CustomerContact.objects.get_or_create(
            customer=al_noor, name="Rashid Al-Marri",
            defaults={"position": "Site engineer", "phone": "+974 5000 0011",
                      "is_primary": True},
        )  # fmt: skip
        CustomerContact.objects.get_or_create(
            customer=al_noor, name="Huda Saleh",
            defaults={"position": "Accounts payable", "email": "accounts@alnoor.example"},
        )  # fmt: skip
        CustomerAddress.objects.get_or_create(
            customer=al_noor, label="Head office",
            defaults={"kind": AddressKind.BILLING, "line1": "Building 12, C Ring Road",
                      "area": "Al Sadd"},
        )  # fmt: skip
        CustomerAddress.objects.get_or_create(
            customer=al_noor, label="Lusail site",
            defaults={"kind": AddressKind.SITE, "line1": "Plot 44, Marina District",
                      "area": "Lusail", "is_default": True},
        )  # fmt: skip

    trade, _ = CustomerGroup.objects.get_or_create(
        organization=org, code="TRADE",
        defaults={"name": "Trade accounts", "price_type": PriceType.WHOLESALE},
    )  # fmt: skip
    gulf, created = Customer.objects.get_or_create(
        organization=org, code="C-0003",
        defaults={"name": "Gulf Fixings Trading", "customer_type": CustomerType.WHOLESALE,
                  "group": trade, "phone": "+974 4400 1203",
                  "email": "orders@gulffixings.example", "credit_limit": Decimal("20000"),
                  "payment_terms_days": 15, "commercial_registration": "CR-200871"},
    )  # fmt: skip
    if created:
        CustomerContact.objects.create(
            customer=gulf, name="Omar Haddad", position="Purchasing", is_primary=True,
            phone="+974 5512 3344",
        )  # fmt: skip
        CustomerAddress.objects.create(
            customer=gulf, label="Warehouse", kind=AddressKind.DELIVERY,
            line1="Street 24, Gate 3", area="Industrial Area", is_default=True,
        )  # fmt: skip
    Customer.objects.get_or_create(
        organization=org, code="C-0004",
        defaults={"name": "Fatima Al-Kuwari", "customer_type": CustomerType.RETAIL,
                  "phone": "+974 6600 4455"},
    )  # fmt: skip
