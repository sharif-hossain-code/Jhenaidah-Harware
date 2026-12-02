"""A starting chart of accounts and the default posting mappings.

This is an illustrative setup so that the system can post from day one. It is not
an approved accounting policy: the business's accountant must review the accounts
and mappings (and may change them) before production use. See ADR-0011 and
docs/accounting/ACCOUNTING_POLICY.md.
"""

from __future__ import annotations

import datetime
from typing import Any

from django.db import transaction

from .models import (
    CATEGORY_TYPE,
    Account,
    AccountCategory,
    AccountMapping,
    CashBankAccount,
    CashBankKind,
    MappingKey,
)

C = AccountCategory

# (code, name, name_ar, category, control)
DEFAULT_ACCOUNTS: list[tuple[str, str, str, str, bool]] = [
    ("1000", "Cash on hand", "النقد في الصندوق", C.CASH_BANK, False),
    ("1010", "Card settlements clearing", "تسويات البطاقات", C.CASH_BANK, False),
    ("1020", "Online payments clearing", "مدفوعات المتجر الإلكتروني", C.CASH_BANK, False),
    ("1030", "Bank current account", "الحساب البنكي الجاري", C.CASH_BANK, False),
    ("1040", "Till cash transfers", "تحويلات نقد الصندوق", C.CURRENT_ASSET, False),
    ("1100", "Accounts receivable", "الذمم المدينة", C.RECEIVABLE, True),
    ("1200", "Inventory", "المخزون", C.INVENTORY, True),
    ("1210", "Goods in transit", "بضاعة في الطريق", C.INVENTORY, True),
    ("1300", "Prepaid expenses", "مصروفات مدفوعة مقدماً", C.CURRENT_ASSET, False),
    ("1500", "Fixed assets", "الأصول الثابتة", C.FIXED_ASSET, False),
    ("2000", "Accounts payable", "الذمم الدائنة", C.PAYABLE, True),
    ("2010", "Goods received not invoiced", "بضاعة مستلمة غير مفوترة", C.CURRENT_LIABILITY, True),
    ("2020", "Accrued freight", "شحن مستحق", C.CURRENT_LIABILITY, False),
    ("2100", "Accrued expenses", "مصروفات مستحقة", C.CURRENT_LIABILITY, False),
    ("3000", "Owner's capital", "رأس المال", C.EQUITY, False),
    ("3100", "Opening balances", "الأرصدة الافتتاحية", C.EQUITY, False),
    ("3200", "Retained earnings", "الأرباح المحتجزة", C.EQUITY, False),
    ("4000", "Sales of goods", "مبيعات البضائع", C.REVENUE, False),
    ("4010", "Sales discounts", "خصومات المبيعات", C.REVENUE, False),
    ("4020", "Sales returns", "مردودات المبيعات", C.REVENUE, False),
    ("4100", "Delivery charges", "رسوم التوصيل", C.REVENUE, False),
    ("4900", "Other income", "إيرادات أخرى", C.OTHER_INCOME, False),
    ("5000", "Cost of goods sold", "تكلفة البضاعة المباعة", C.COST_OF_SALES, False),
    ("5010", "Purchase price differences", "فروقات أسعار الشراء", C.COST_OF_SALES, False),
    ("5020", "Inventory adjustments", "تسويات المخزون", C.COST_OF_SALES, False),
    ("5030", "Stock written off", "مخزون مشطوب", C.COST_OF_SALES, False),
    ("6000", "Salaries and wages", "الرواتب والأجور", C.EXPENSE, False),
    ("6100", "Rent", "الإيجار", C.EXPENSE, False),
    ("6200", "Utilities", "المرافق", C.EXPENSE, False),
    ("6300", "Fuel and vehicles", "الوقود والمركبات", C.EXPENSE, False),
    ("6400", "Cash over and short", "فروقات النقد", C.EXPENSE, False),
    ("6900", "General expenses", "مصروفات عامة", C.EXPENSE, False),
]

M = MappingKey
DEFAULT_MAPPINGS: dict[str, str] = {
    M.POS_CASH: "1000",
    M.CARD_CLEARING: "1010",
    M.GATEWAY_CLEARING: "1020",
    M.BANK: "1030",
    M.CASH_TRANSFER: "1040",
    M.ACCOUNTS_RECEIVABLE: "1100",
    M.INVENTORY: "1200",
    M.GOODS_IN_TRANSIT: "1210",
    M.ACCOUNTS_PAYABLE: "2000",
    M.GRNI: "2010",
    M.ACCRUED_FREIGHT: "2020",
    M.OPENING_EQUITY: "3100",
    M.RETAINED_EARNINGS: "3200",
    M.SALES_REVENUE: "4000",
    M.SALES_DISCOUNTS: "4010",
    M.SALES_RETURNS: "4020",
    M.DELIVERY_INCOME: "4100",
    M.COGS: "5000",
    M.PURCHASE_PRICE_VARIANCE: "5010",
    M.INVENTORY_ADJUSTMENT: "5020",
    M.INVENTORY_WRITE_OFF: "5030",
    M.CASH_OVER_SHORT: "6400",
}

DEFAULT_CASH_BANK: list[tuple[str, str, str]] = [
    ("Till cash", CashBankKind.CASH, "1000"),
    ("Card settlements", CashBankKind.CLEARING, "1010"),
    ("Online payments", CashBankKind.CLEARING, "1020"),
    ("Main bank account", CashBankKind.BANK, "1030"),
]

# Mappings apply from this date unless the accountant adds later ones.
MAPPINGS_FROM = datetime.date(2000, 1, 1)


def install_default_chart(organization_id: Any, *, user: Any = None) -> dict[str, int]:
    """Add the starting accounts, mappings and cash/bank accounts that are missing.
    Existing accounts and mappings are never changed."""
    created = {"accounts": 0, "mappings": 0, "cash_bank": 0}
    with transaction.atomic():
        by_code = {a.code: a for a in Account.objects.filter(organization_id=organization_id)}
        for code, name, name_ar, category, control in DEFAULT_ACCOUNTS:
            if code in by_code:
                continue
            by_code[code] = Account.objects.create(
                organization_id=organization_id,
                code=code,
                name=name,
                name_ar=name_ar,
                category=category,
                type=CATEGORY_TYPE[category],
                is_control=control,
            )
            created["accounts"] += 1
        mapped = set(
            AccountMapping.objects.filter(organization_id=organization_id).values_list(
                "key", flat=True
            )
        )
        for key, code in DEFAULT_MAPPINGS.items():
            if key in mapped:
                continue
            AccountMapping.objects.create(
                organization_id=organization_id,
                key=key,
                account=by_code[code],
                effective_from=MAPPINGS_FROM,
                created_by=user,
            )
            created["mappings"] += 1
        names = {
            n.lower()
            for n in CashBankAccount.objects.filter(organization_id=organization_id).values_list(
                "name", flat=True
            )
        }
        for name, kind, code in DEFAULT_CASH_BANK:
            if name.lower() in names:
                continue
            CashBankAccount.objects.create(
                organization_id=organization_id, name=name, kind=kind, account=by_code[code]
            )
            created["cash_bank"] += 1
    return created
