"""Development data for employees, leave types and pay (``seed_dev_data``). Idempotent."""

from __future__ import annotations

import datetime
from decimal import Decimal
from typing import Any

from apps.accounting.posting import business_today
from apps.organizations.models import Branch, Organization
from apps.organizations.numbering import next_number

from .models import (
    BranchAssignment,
    Compensation,
    CompensationLine,
    ComponentKind,
    Department,
    Employee,
    LeaveType,
    PayComponent,
)

DEPARTMENTS = [("SALES", "Sales"), ("STORE", "Stores and yard"), ("LOG", "Delivery")]
LEAVE_TYPES = [("ANNUAL", "Annual leave", True), ("SICK", "Sick leave", True),
               ("UNPAID", "Unpaid leave", False)]  # fmt: skip
COMPONENTS = [("HOUSING", "Housing allowance", ComponentKind.EARNING),
              ("TRANSPORT", "Transport allowance", ComponentKind.EARNING),
              ("LOAN", "Salary advance repayment", ComponentKind.DEDUCTION)]  # fmt: skip
# full name, job title, department, branch, login
STAFF = [
    ("Doha Cashier", "Cashier", "SALES", "DOH", "doha.cashier"),
    ("Doha Salesperson", "Sales executive", "SALES", "DOH", "doha.sales"),
    ("Rashid Khan", "Driver", "LOG", "DOH", "driver1"),
    ("Ravi Kumar", "Yard storekeeper", "STORE", "IND", None),
]


def seed_sample_hr(org: Organization, branches: dict[str, Branch], users: dict[str, Any],
                   by: Any) -> None:  # fmt: skip
    departments = {
        code: Department.objects.get_or_create(
            organization=org, code=code, defaults={"name": name}
        )[0]  # fmt: skip
        for code, name in DEPARTMENTS
    }
    for code, name, paid in LEAVE_TYPES:
        LeaveType.objects.get_or_create(organization=org, code=code,
                                        defaults={"name": name, "paid": paid})  # fmt: skip
    components = {
        code: PayComponent.objects.get_or_create(
            organization=org, code=code, defaults={"name": name, "kind": kind}
        )[0]  # fmt: skip
        for code, name, kind in COMPONENTS
    }
    hired = business_today().replace(month=1, day=1) - datetime.timedelta(days=365)
    for full_name, job, dept, branch, login in STAFF:
        user = users.get(login) if login else None
        found = Employee.objects.filter(organization=org, full_name=full_name).first()
        if found is not None:
            continue
        employee = Employee.objects.create(
            organization=org, number=next_number(org.pk, "EMP", width=4), user=user,
            full_name=full_name, job_title=job, department=departments[dept], hire_date=hired,
        )  # fmt: skip
        BranchAssignment.objects.create(employee=employee, branch=branches[branch],
                                        starts_on=hired, created_by=by)  # fmt: skip
        if login == "doha.cashier":
            comp = Compensation.objects.create(
                organization=org, employee=employee, starts_on=hired,
                base_salary=Decimal("3500.00"), commission_rate=Decimal("1.00"), created_by=by,
                note="Sample pay terms",
            )  # fmt: skip
            CompensationLine.objects.create(compensation=comp, component=components["HOUSING"],
                                            amount=Decimal("800.00"))  # fmt: skip
