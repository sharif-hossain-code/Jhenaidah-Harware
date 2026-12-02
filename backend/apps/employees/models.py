"""Employee records, shifts, attendance, leave and payroll records (Phase 9). ADR-0015.

- An employee belongs to branches through dated assignments, and staff see an
  employee only in branches where they hold the permission (or organization-wide).
- Personal details (ID, date of birth, bank account, emergency contact) are shown only
  to ``employees.manage``; pay is shown only to ``payroll.view``. Pay terms are never
  edited: a raise is a new ``Compensation`` from a date.
- Payroll runs are *records* of what the business decided to pay, calculated from
  configurable components. They are not statutory payroll, not WPS files and are not
  posted to the books (that needs the accountant's approval of a posting policy).
"""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models import F, Q

from apps.core.decimals import AmountField
from apps.core.models import UUIDModel
from apps.organizations.models import Branch, Organization

USER = settings.AUTH_USER_MODEL


class Department(UUIDModel):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    code = models.CharField(max_length=20)
    name = models.CharField(max_length=120)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint("organization", "code", name="uniq_department_code"),
        ]

    def __str__(self) -> str:
        return self.name


class EmployeeStatus(models.TextChoices):
    ACTIVE = "active", "Working"
    LEFT = "left", "Left the business"


class Employee(UUIDModel):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    number = models.CharField(max_length=20)
    user = models.OneToOneField(
        USER, on_delete=models.PROTECT, null=True, blank=True, related_name="employee"
    )
    full_name = models.CharField(max_length=200)
    full_name_ar = models.CharField(max_length=200, blank=True)
    job_title = models.CharField(max_length=120)
    department = models.ForeignKey(
        Department, on_delete=models.PROTECT, null=True, blank=True, related_name="employees"
    )
    phone = models.CharField(max_length=30, blank=True)
    email = models.EmailField(blank=True)
    hire_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    status = models.CharField(
        max_length=10, choices=EmployeeStatus.choices, default=EmployeeStatus.ACTIVE
    )
    # Personal details: only for employees.manage.
    national_id = models.CharField(max_length=30, blank=True)
    nationality = models.CharField(max_length=60, blank=True)
    date_of_birth = models.DateField(null=True, blank=True)
    bank_iban = models.CharField(max_length=34, blank=True)
    emergency_contact = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["number"]
        constraints = [
            models.UniqueConstraint("organization", "number", name="uniq_employee_number"),
            models.CheckConstraint(
                condition=Q(end_date__isnull=True) | Q(end_date__gte=F("hire_date")),
                name="employee_end_after_hire",
            ),
            models.CheckConstraint(
                condition=~Q(status="left") | Q(end_date__isnull=False),
                name="employee_left_has_end_date",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.number} {self.full_name}"


class BranchAssignment(UUIDModel):
    """Where an employee works, from a date. One current primary branch at most."""

    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="assignments")
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="+")
    primary = models.BooleanField(default=True)
    starts_on = models.DateField()
    ends_on = models.DateField(null=True, blank=True)
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["-starts_on"]
        constraints = [
            models.CheckConstraint(
                condition=Q(ends_on__isnull=True) | Q(ends_on__gte=F("starts_on")),
                name="assignment_period",
            ),
            models.UniqueConstraint(
                "employee",
                condition=Q(ends_on__isnull=True, primary=True),
                name="uniq_current_primary_branch",
            ),  # fmt: skip
            models.UniqueConstraint(
                "employee",
                "branch",
                condition=Q(ends_on__isnull=True),
                name="uniq_current_branch_assignment",
            ),  # fmt: skip
        ]


class Shift(UUIDModel):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="shifts")
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="+")
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    note = models.CharField(max_length=200, blank=True)
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["starts_at"]
        constraints = [
            models.CheckConstraint(condition=Q(ends_at__gt=F("starts_at")), name="shift_period"),
        ]


class AttendanceStatus(models.TextChoices):
    PRESENT = "present", "Present"
    ABSENT = "absent", "Absent"
    LEAVE = "leave", "On leave"
    OFF = "off", "Day off"


class Attendance(UUIDModel):
    """One record per employee and day, kept by the branch. Corrections need a reason
    and are audited with the before and after values."""

    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="attendance")
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="+")
    date = models.DateField()
    status = models.CharField(max_length=10, choices=AttendanceStatus.choices)
    check_in = models.DateTimeField(null=True, blank=True)
    check_out = models.DateTimeField(null=True, blank=True)
    note = models.CharField(max_length=200, blank=True)
    recorded_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["-date"]
        constraints = [
            models.UniqueConstraint("employee", "date", name="uniq_attendance_day"),
            models.CheckConstraint(
                condition=~Q(status="present") | Q(check_in__isnull=False),
                name="attendance_present_has_check_in",
            ),
            models.CheckConstraint(
                condition=Q(check_out__isnull=True)
                | (Q(check_in__isnull=False) & Q(check_out__gt=F("check_in"))),
                name="attendance_check_out_after_in",
            ),
        ]


class LeaveType(UUIDModel):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    code = models.CharField(max_length=20)
    name = models.CharField(max_length=120)
    paid = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint("organization", "code", name="uniq_leave_type_code"),
        ]


class LeaveStatus(models.TextChoices):
    REQUESTED = "requested", "Waiting for approval"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"
    CANCELLED = "cancelled", "Cancelled"


class LeaveRequest(UUIDModel):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    number = models.CharField(max_length=20)
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="leave")
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="+")
    leave_type = models.ForeignKey(LeaveType, on_delete=models.PROTECT, related_name="+")
    starts_on = models.DateField()
    ends_on = models.DateField()
    days = models.PositiveIntegerField()
    reason = models.CharField(max_length=300, blank=True)
    status = models.CharField(
        max_length=10, choices=LeaveStatus.choices, default=LeaveStatus.REQUESTED
    )
    decision_note = models.CharField(max_length=300, blank=True)
    decided_by = models.ForeignKey(
        USER, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["-starts_on"]
        constraints = [
            models.UniqueConstraint("organization", "number", name="uniq_leave_number"),
            models.CheckConstraint(condition=Q(ends_on__gte=F("starts_on")), name="leave_period"),
            models.CheckConstraint(condition=Q(days__gt=0), name="leave_days_gt_0"),
            models.CheckConstraint(
                condition=~Q(status="rejected") | ~Q(decision_note=""),
                name="leave_rejected_has_reason",
            ),
        ]


class ComponentKind(models.TextChoices):
    EARNING = "earning", "Earning"
    DEDUCTION = "deduction", "Deduction"


class PayComponent(UUIDModel):
    """A configurable fixed monthly amount: an allowance, or a deduction such as a loan."""

    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    code = models.CharField(max_length=20)
    name = models.CharField(max_length=120)
    kind = models.CharField(max_length=10, choices=ComponentKind.choices)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["kind", "name"]
        constraints = [
            models.UniqueConstraint("organization", "code", name="uniq_pay_component_code"),
        ]


class Compensation(UUIDModel):
    """Pay terms from a date. Never edited: a change is a new row from a later date."""

    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="pay")
    starts_on = models.DateField()
    base_salary = AmountField()
    commission_rate = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    note = models.CharField(max_length=200, blank=True)
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["-starts_on"]
        constraints = [
            models.UniqueConstraint("employee", "starts_on", name="uniq_compensation_start"),
            models.CheckConstraint(condition=Q(base_salary__gte=0), name="compensation_base_gte_0"),
            models.CheckConstraint(
                condition=Q(commission_rate__gte=0, commission_rate__lte=100),
                name="compensation_rate_0_100",
            ),
        ]


class CompensationLine(UUIDModel):
    compensation = models.ForeignKey(Compensation, on_delete=models.CASCADE, related_name="lines")
    component = models.ForeignKey(PayComponent, on_delete=models.PROTECT, related_name="+")
    amount = AmountField()

    class Meta:
        constraints = [
            models.UniqueConstraint("compensation", "component", name="uniq_compensation_line"),
            models.CheckConstraint(condition=Q(amount__gt=0), name="compensation_line_gt_0"),
        ]


class RunStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    APPROVED = "approved", "Approved"


class PayrollRun(UUIDModel):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")
    number = models.CharField(max_length=20)
    year = models.PositiveIntegerField()
    month = models.PositiveIntegerField()
    days_basis = models.PositiveIntegerField(default=30)
    status = models.CharField(max_length=10, choices=RunStatus.choices, default=RunStatus.DRAFT)
    total_net = AmountField(default=0)
    skipped = models.JSONField(default=list, blank=True)
    prepared_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    calculated_at = models.DateTimeField()
    approved_by = models.ForeignKey(
        USER, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    approved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-year", "-month"]
        constraints = [
            models.UniqueConstraint("organization", "year", "month", name="uniq_payroll_period"),
            models.CheckConstraint(condition=Q(month__gte=1, month__lte=12), name="payroll_month"),
            models.CheckConstraint(
                condition=Q(days_basis__gte=28, days_basis__lte=31), name="payroll_days_basis"
            ),
            models.CheckConstraint(
                condition=Q(approved_by__isnull=True) | ~Q(approved_by=F("prepared_by")),
                name="payroll_four_eyes",
            ),
            models.CheckConstraint(
                condition=~Q(status="approved") | Q(approved_by__isnull=False),
                name="payroll_approved_has_approver",
            ),
        ]


class Payslip(UUIDModel):
    run = models.ForeignKey(PayrollRun, on_delete=models.CASCADE, related_name="payslips")
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="+")
    compensation = models.ForeignKey(Compensation, on_delete=models.PROTECT, related_name="+")
    days_employed = models.PositiveIntegerField()
    base_pay = AmountField()
    earnings = AmountField()
    deductions = AmountField()
    unpaid_leave_days = models.PositiveIntegerField(default=0)
    unpaid_leave = AmountField(default=0)
    commission_sales = AmountField(default=0)
    commission = AmountField(default=0)
    net = AmountField()
    lines = models.JSONField(default=list)

    class Meta:
        ordering = ["employee__number"]
        constraints = [
            models.UniqueConstraint("run", "employee", name="uniq_payslip_employee"),
            models.CheckConstraint(condition=Q(net__gte=0), name="payslip_net_gte_0"),
            models.CheckConstraint(
                condition=Q(
                    net=F("base_pay")
                    + F("earnings")
                    + F("commission")
                    - F("deductions")
                    - F("unpaid_leave")
                ),
                name="payslip_net_adds_up",
            ),  # fmt: skip
        ]
