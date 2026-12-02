"""Employees, shifts, attendance, leave and payroll records (Phase 9). See ADR-0015.

Who may do what:

- ``employees.view`` sees employees working in the branches where it is held;
  ``employees.manage`` (organization-wide) adds and edits them, sees personal details,
  moves them between branches and decides leave.
- ``attendance.view`` and ``attendance.manage`` keep shifts, attendance and leave
  requests for employees of their branches.
- ``payroll.view``, ``payroll.manage`` and ``payroll.approve`` are organization-wide.
  A run is approved by someone other than the person who last calculated it.

Payroll here is a record of pay decided by the business from configurable
components. It is not statutory payroll and not a WPS file (spec 1.1, 7.14).
"""

from __future__ import annotations

import calendar
import datetime
from decimal import Decimal
from typing import Any

from django.db import transaction
from django.db.models import Q, QuerySet, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import APIException, PermissionDenied

from apps.access.services import has_permission, scoped_branches
from apps.accounting.posting import business_today, day_bounds
from apps.audit.services import record_event
from apps.core.decimals import q_money
from apps.organizations.models import Branch
from apps.organizations.numbering import next_number

from .models import (
    Attendance,
    AttendanceStatus,
    BranchAssignment,
    Compensation,
    CompensationLine,
    ComponentKind,
    Employee,
    EmployeeStatus,
    LeaveRequest,
    LeaveStatus,
    LeaveType,
    PayComponent,
    PayrollRun,
    Payslip,
    RunStatus,
    Shift,
)

ZERO = Decimal(0)
OPEN_LEAVE = [LeaveStatus.REQUESTED, LeaveStatus.APPROVED]
DISCLAIMER = (
    "Payroll records only. This is not statutory payroll and not a WPS salary file: "
    "Qatar-specific payroll rules have not been confirmed or validated."
)
PERSONAL_FIELDS = ("national_id", "nationality", "date_of_birth", "bank_iban",
                   "emergency_contact")  # fmt: skip


class HRError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "hr_error"

    def __init__(self, detail: str, code: str | None = None) -> None:
        super().__init__(detail, code or self.default_code)


class HRConflict(HRError):
    status_code = status.HTTP_409_CONFLICT  # type: ignore[assignment]
    default_code = "hr_conflict"


def _audit(action: str, entity: Any, user: Any, request: Any = None, branch: Any = None,
           **meta: Any) -> None:  # fmt: skip
    record_event(action, actor=user, organization_id=user.organization_id,
                 branch_id=getattr(branch, "pk", None), entity=entity, request=request,
                 metadata=meta)  # fmt: skip


# --- Who sees whom ----------------------------------------------------------------


def current_branch_ids(employee: Employee, on: datetime.date | None = None) -> list[Any]:
    on = on or business_today()
    return list(
        employee.assignments.filter(Q(ends_on__isnull=True) | Q(ends_on__gte=on),
                                    starts_on__lte=on).values_list("branch_id", flat=True)
    )  # fmt: skip


def primary_branch(employee: Employee) -> Branch | None:
    row = employee.assignments.filter(ends_on__isnull=True, primary=True).select_related("branch")
    first = row.first()
    return first.branch if first else None


def visible_employees(user: Any, code: str) -> QuerySet[Employee]:
    """Employees working today in a branch where ``user`` holds ``code``."""
    qs = Employee.objects.filter(organization_id=user.organization_id)
    if has_permission(user, code):
        return qs
    today = business_today()
    branches = scoped_branches(user, code)
    return qs.filter(
        Q(assignments__ends_on__isnull=True) | Q(assignments__ends_on__gte=today),
        assignments__starts_on__lte=today, assignments__branch__in=branches,
    ).distinct()  # fmt: skip


def can_for_employee(user: Any, code: str, employee: Employee) -> bool:
    if has_permission(user, code):
        return True
    branches = Branch.objects.filter(pk__in=current_branch_ids(employee))
    return any(has_permission(user, code, branch=b) for b in branches)


def _require(user: Any, code: str, **target: Any) -> None:
    if not has_permission(user, code, **target):
        raise PermissionDenied("You do not have permission for this.")


# --- Employees ----------------------------------------------------------------------


def create_employee(*, user: Any, branch: Branch, data: dict[str, Any],
                    request: Any = None) -> Employee:  # fmt: skip
    _require(user, "employees.manage")
    if branch.organization_id != user.organization_id:
        raise HRError("Unknown branch.", "invalid_branch")
    with transaction.atomic():
        employee = Employee.objects.create(
            organization_id=user.organization_id,
            number=next_number(user.organization_id, "EMP", width=4), **data,
        )  # fmt: skip
        BranchAssignment.objects.create(employee=employee, branch=branch, primary=True,
                                        starts_on=employee.hire_date, created_by=user)  # fmt: skip
        _audit("employee.created", employee, user, request, branch, number=employee.number)
    return employee


def update_employee(employee: Employee, *, user: Any, data: dict[str, Any],
                    request: Any = None) -> Employee:  # fmt: skip
    _require(user, "employees.manage")
    changed = sorted(k for k, v in data.items() if getattr(employee, k) != v)
    for key, value in data.items():
        setattr(employee, key, value)
    employee.save()
    # Only the names of changed fields: personal details stay out of the audit log.
    _audit("employee.updated", employee, user, request, number=employee.number, fields=changed)
    return employee


def assign_branch(employee: Employee, *, user: Any, branch: Branch, starts_on: datetime.date,
                  primary: bool = True, request: Any = None) -> BranchAssignment:  # fmt: skip
    """Move the employee (``primary``) or add a branch they also work in."""
    _require(user, "employees.manage")
    if branch.organization_id != employee.organization_id:
        raise HRError("Unknown branch.", "invalid_branch")
    if employee.status == EmployeeStatus.LEFT:
        raise HRConflict("This employee has left.", "employee_left")
    with transaction.atomic():
        Employee.objects.select_for_update().get(pk=employee.pk)
        current = employee.assignments.select_for_update().filter(ends_on__isnull=True)
        for row in current:
            if row.branch_id == branch.pk or (primary and row.primary):
                if starts_on <= row.starts_on:
                    raise HRConflict("The new assignment must start after the current one.",
                                     "invalid_date")  # fmt: skip
                row.ends_on = starts_on - datetime.timedelta(days=1)
                row.save(update_fields=["ends_on", "updated_at"])
        made = BranchAssignment.objects.create(employee=employee, branch=branch, primary=primary,
                                               starts_on=starts_on, created_by=user)  # fmt: skip
        _audit("employee.assigned", employee, user, request, branch, primary=primary,
               starts_on=starts_on.isoformat())  # fmt: skip
    return made


def end_assignment(assignment: BranchAssignment, *, user: Any, ends_on: datetime.date,
                   request: Any = None) -> BranchAssignment:  # fmt: skip
    _require(user, "employees.manage")
    if assignment.ends_on is not None:
        raise HRConflict("This assignment has already ended.", "invalid_state")
    if ends_on < assignment.starts_on:
        raise HRError("The end cannot be before the start.", "invalid_date")
    assignment.ends_on = ends_on
    assignment.save(update_fields=["ends_on", "updated_at"])
    _audit("employee.assignment_ended", assignment.employee, user, request, assignment.branch,
           ends_on=ends_on.isoformat())  # fmt: skip
    return assignment


def mark_left(employee: Employee, *, user: Any, end_date: datetime.date,
              request: Any = None) -> Employee:  # fmt: skip
    _require(user, "employees.manage")
    if employee.status == EmployeeStatus.LEFT:
        raise HRConflict("This employee has already left.", "invalid_state")
    if end_date < employee.hire_date:
        raise HRError("The last day cannot be before the hire date.", "invalid_date")
    with transaction.atomic():
        employee.status, employee.end_date = EmployeeStatus.LEFT, end_date
        employee.save(update_fields=["status", "end_date", "updated_at"])
        employee.assignments.filter(ends_on__isnull=True).update(ends_on=end_date)
        _audit("employee.left", employee, user, request, end_date=end_date.isoformat())
    return employee


# --- Shifts and attendance ----------------------------------------------------------


def _working_branch(employee: Employee, branch: Branch, user: Any, code: str,
                    on: datetime.date) -> None:  # fmt: skip
    if branch.pk not in current_branch_ids(employee, on):
        raise HRError("The employee does not work in that branch on that day.", "not_in_branch")
    _require(user, code, branch=branch)


def add_shift(
    *,
    user: Any,
    employee: Employee,
    branch: Branch,
    starts_at: datetime.datetime,
    ends_at: datetime.datetime,
    note: str = "",
    request: Any = None,
) -> Shift:
    if ends_at <= starts_at:
        raise HRError("A shift ends after it starts.", "invalid_period")
    if ends_at - starts_at > datetime.timedelta(hours=16):
        raise HRError("A shift is at most 16 hours.", "invalid_period")
    _working_branch(employee, branch, user, "attendance.manage", timezone.localdate(starts_at))
    with transaction.atomic():
        Employee.objects.select_for_update().get(pk=employee.pk)
        if employee.shifts.filter(starts_at__lt=ends_at, ends_at__gt=starts_at).exists():
            raise HRConflict("The employee already has a shift at that time.", "shift_overlap")
        shift = Shift.objects.create(organization_id=employee.organization_id, employee=employee,
                                     branch=branch, starts_at=starts_at, ends_at=ends_at,
                                     note=note.strip(), created_by=user)  # fmt: skip
        _audit("shift.created", shift, user, request, branch, employee=employee.number)
    return shift


def remove_shift(shift: Shift, *, user: Any, request: Any = None) -> None:
    _require(user, "attendance.manage", branch=shift.branch)
    if shift.starts_at <= timezone.now():
        raise HRConflict("A shift that has started is kept; record attendance instead.",
                         "shift_started")  # fmt: skip
    _audit("shift.removed", shift, user, request, shift.branch, employee=shift.employee.number,
           starts_at=shift.starts_at.isoformat())  # fmt: skip
    shift.delete()


def record_attendance(*, user: Any, employee: Employee, branch: Branch, date: datetime.date,
                      status: str, check_in: datetime.datetime | None = None,
                      check_out: datetime.datetime | None = None, note: str = "",
                      reason: str = "", request: Any = None) -> Attendance:  # fmt: skip
    """Record a day, or correct it with a reason (the audit keeps before and after)."""
    if date > business_today():
        raise HRError("Attendance is recorded on or after the day.", "future_date")
    if status == AttendanceStatus.PRESENT and check_in is None:
        raise HRError("Give the time the employee arrived.", "check_in_required")
    if status != AttendanceStatus.PRESENT:
        check_in = check_out = None
    if check_out is not None and check_in is not None and check_out <= check_in:
        raise HRError("Leaving is after arriving.", "invalid_period")
    _working_branch(employee, branch, user, "attendance.manage", date)
    with transaction.atomic():
        Employee.objects.select_for_update().get(pk=employee.pk)
        row = Attendance.objects.filter(employee=employee, date=date).first()
        values = {"branch": branch, "status": status, "check_in": check_in,
                  "check_out": check_out, "note": note.strip(), "recorded_by": user}  # fmt: skip
        if row is None:
            row = Attendance.objects.create(organization_id=employee.organization_id,
                                            employee=employee, date=date, **values)  # fmt: skip
            _audit("attendance.recorded", row, user, request, branch, employee=employee.number,
                   date=date.isoformat(), status=status)  # fmt: skip
            return row
        if not reason.strip():
            raise HRError("Say why the day is being corrected.", "reason_required")
        before = _attendance_values(row)
        for key, value in values.items():
            setattr(row, key, value)
        row.save()
        _audit("attendance.corrected", row, user, request, branch, employee=employee.number,
               date=date.isoformat(), reason=reason.strip(), before=before,
               after=_attendance_values(row))  # fmt: skip
    return row


def _attendance_values(row: Attendance) -> dict[str, Any]:
    return {"status": row.status, "branch": str(row.branch_id),
            "check_in": row.check_in.isoformat() if row.check_in else None,
            "check_out": row.check_out.isoformat() if row.check_out else None}  # fmt: skip


# --- Leave --------------------------------------------------------------------------


def request_leave(*, user: Any, employee: Employee, leave_type: LeaveType,
                  starts_on: datetime.date, ends_on: datetime.date, reason: str = "",
                  request: Any = None) -> LeaveRequest:  # fmt: skip
    if ends_on < starts_on:
        raise HRError("Leave ends on or after the day it starts.", "invalid_period")
    if not leave_type.is_active or leave_type.organization_id != employee.organization_id:
        raise HRError("Choose an active leave type.", "invalid_leave_type")
    if employee.status == EmployeeStatus.LEFT:
        raise HRConflict("This employee has left.", "employee_left")
    branch = primary_branch(employee)
    if branch is None:
        raise HRConflict("The employee has no branch.", "not_in_branch")
    _require(user, "attendance.manage", branch=branch)
    with transaction.atomic():
        Employee.objects.select_for_update().get(pk=employee.pk)
        clash = employee.leave.filter(status__in=OPEN_LEAVE, starts_on__lte=ends_on,
                                      ends_on__gte=starts_on)  # fmt: skip
        if clash.exists():
            raise HRConflict("The employee already has leave on those days.", "leave_overlap")
        leave = LeaveRequest.objects.create(
            organization_id=employee.organization_id,
            number=next_number(employee.organization_id, "LV"), employee=employee,
            branch=branch, leave_type=leave_type, starts_on=starts_on, ends_on=ends_on,
            days=(ends_on - starts_on).days + 1, reason=reason.strip(), created_by=user,
        )  # fmt: skip
        _audit("leave.requested", leave, user, request, branch, number=leave.number,
               employee=employee.number, days=leave.days)  # fmt: skip
    return leave


def decide_leave(leave: LeaveRequest, *, user: Any, approve: bool, note: str = "",
                 request: Any = None) -> LeaveRequest:  # fmt: skip
    _require(user, "employees.manage")
    if not approve and not note.strip():
        raise HRError("Say why the leave is refused.", "reason_required")
    with transaction.atomic():
        leave = LeaveRequest.objects.select_for_update().get(pk=leave.pk)
        if leave.status != LeaveStatus.REQUESTED:
            raise HRConflict("This request has already been decided.", "invalid_state")
        if approve and leave.employee.pk == getattr(getattr(user, "employee", None), "pk", None):
            raise HRConflict("Someone else approves your own leave.", "own_leave")
        leave.status = LeaveStatus.APPROVED if approve else LeaveStatus.REJECTED
        leave.decision_note, leave.decided_by, leave.decided_at = (note.strip(), user,
                                                                   timezone.now())  # fmt: skip
        leave.save()
        _audit(f"leave.{leave.status}", leave, user, request, leave.branch, number=leave.number)
    return leave


def cancel_leave(leave: LeaveRequest, *, user: Any, note: str = "",
                 request: Any = None) -> LeaveRequest:  # fmt: skip
    """Before a decision, the branch can withdraw it; approved leave only HR cancels."""
    code = "employees.manage" if leave.status == LeaveStatus.APPROVED else "attendance.manage"
    _require(user, code, branch=leave.branch)
    with transaction.atomic():
        leave = LeaveRequest.objects.select_for_update().get(pk=leave.pk)
        if leave.status not in OPEN_LEAVE:
            raise HRConflict("Only open or approved leave can be cancelled.", "invalid_state")
        leave.status, leave.decision_note = LeaveStatus.CANCELLED, note.strip()
        leave.save(update_fields=["status", "decision_note", "updated_at"])
        _audit("leave.cancelled", leave, user, request, leave.branch, number=leave.number)
    return leave


# --- Pay terms ----------------------------------------------------------------------


def set_compensation(employee: Employee, *, user: Any, starts_on: datetime.date,
                     base_salary: Decimal, commission_rate: Decimal,
                     lines: list[tuple[PayComponent, Decimal]], note: str = "",
                     request: Any = None) -> Compensation:  # fmt: skip
    _require(user, "payroll.manage")
    if base_salary < 0 or not (ZERO <= commission_rate <= 100):
        raise HRError("Pay and commission must be zero or more (commission up to 100 %).",
                      "invalid_amount")  # fmt: skip
    seen = set()
    for component, amount in lines:
        if component.organization_id != employee.organization_id or not component.is_active:
            raise HRError("Choose active pay components.", "invalid_component")
        if amount <= 0 or component.pk in seen:
            raise HRError("Each component once, with an amount above zero.", "invalid_amount")
        seen.add(component.pk)
    with transaction.atomic():
        Employee.objects.select_for_update().get(pk=employee.pk)
        if employee.pay.filter(starts_on__gte=starts_on).exists():
            raise HRConflict("New pay terms start after the current ones.", "invalid_date")
        locked = PayrollRun.objects.filter(organization_id=employee.organization_id,
                                           status=RunStatus.APPROVED)  # fmt: skip
        last = locked.order_by("-year", "-month").first()
        if last and starts_on <= _month_end(last.year, last.month):
            raise HRConflict("Pay for an approved month cannot change.", "period_approved")
        comp = Compensation.objects.create(
            organization_id=employee.organization_id, employee=employee, starts_on=starts_on,
            base_salary=q_money(base_salary), commission_rate=commission_rate,
            note=note.strip(), created_by=user,
        )  # fmt: skip
        CompensationLine.objects.bulk_create(
            CompensationLine(compensation=comp, component=c, amount=q_money(a)) for c, a in lines
        )
        # The amounts stay out of the audit log; it says who changed pay and from when.
        _audit("compensation.set", employee, user, request, employee=employee.number,
               starts_on=starts_on.isoformat())  # fmt: skip
    return comp


# --- Payroll runs -------------------------------------------------------------------


def _month_end(year: int, month: int) -> datetime.date:
    return datetime.date(year, month, calendar.monthrange(year, month)[1])


def _overlap_days(a0: datetime.date, a1: datetime.date, b0: datetime.date,
                  b1: datetime.date) -> int:  # fmt: skip
    start, end = max(a0, b0), min(a1, b1)
    return max((end - start).days + 1, 0)


def commission_sales(employee: Employee, start: datetime.date, end: datetime.date) -> Decimal:
    """Net sales credited to the employee's login in the period: till sales they
    completed less refunds of those sales, plus invoices of sales orders they took less
    credit notes on them. See docs/development/KPI_DEFINITIONS.md."""
    if employee.user_id is None:
        return ZERO
    from apps.orders.models import SalesCreditNote, SalesInvoice
    from apps.sales.models import Sale, SaleReturn, SaleStatus

    since, until = day_bounds(start, end)
    org = employee.organization_id

    def total(qs: Any, field: str) -> Decimal:
        return qs.aggregate(v=Coalesce(Sum(field), ZERO))["v"]

    till = total(Sale.objects.filter(organization_id=org, completed_by_id=employee.user_id,
                                     status=SaleStatus.COMPLETED, completed_at__gte=since,
                                     completed_at__lt=until), "total")  # fmt: skip
    refunds = total(SaleReturn.objects.filter(organization_id=org,
                                              sale__completed_by_id=employee.user_id,
                                              created_at__gte=since, created_at__lt=until),
                    "refund_total")  # fmt: skip
    invoiced = total(
        SalesInvoice.objects.filter(
            organization_id=org,
            order__created_by_id=employee.user_id,
            date__gte=start,
            date__lte=end,
        ),
        "total",
    )
    credited = total(
        SalesCreditNote.objects.filter(
            organization_id=org,
            invoice__order__created_by_id=employee.user_id,
            date__gte=start,
            date__lte=end,
        ),
        "total",
    )
    return max(till - refunds + invoiced - credited, ZERO)


def _payslip(run: PayrollRun, employee: Employee, comp: Compensation) -> Payslip:
    start, end = datetime.date(run.year, run.month, 1), _month_end(run.year, run.month)
    month_days = (end - start).days + 1
    employed = _overlap_days(employee.hire_date, employee.end_date or end, start, end)
    base = comp.base_salary
    base_pay = q_money(base if employed == month_days else base * employed / month_days)
    lines: list[dict[str, Any]] = [{"code": "BASE", "name": "Base salary", "kind": "earning",
                                    "amount": str(base_pay),
                                    "detail": f"{employed} of {month_days} days"}]  # fmt: skip
    earnings = deductions = ZERO
    for line in comp.lines.select_related("component").order_by("component__code"):
        kind = line.component.kind
        if kind == ComponentKind.EARNING:
            earnings += line.amount
        else:
            deductions += line.amount
        lines.append({"code": line.component.code, "name": line.component.name, "kind": kind,
                      "amount": str(line.amount), "detail": ""})  # fmt: skip
    unpaid_days = sum(
        _overlap_days(lv.starts_on, lv.ends_on, start, end)
        for lv in employee.leave.filter(status=LeaveStatus.APPROVED, leave_type__paid=False,
                                        starts_on__lte=end, ends_on__gte=start)
    )  # fmt: skip
    unpaid = q_money(base / run.days_basis * unpaid_days) if unpaid_days else ZERO
    if unpaid:
        lines.append({"code": "UNPAID", "name": "Unpaid leave", "kind": "deduction",
                      "amount": str(unpaid),
                      "detail": f"{unpaid_days} days × {base} / {run.days_basis}"})  # fmt: skip
    sales = q_money(commission_sales(employee, start, end)) if comp.commission_rate else ZERO
    commission = q_money(sales * comp.commission_rate / 100)
    if commission:
        lines.append({"code": "COMM", "name": "Sales commission", "kind": "earning",
                      "amount": str(commission),
                      "detail": f"{comp.commission_rate} % of {sales}"})  # fmt: skip
    net = base_pay + earnings + commission - deductions - unpaid
    if net < 0:
        raise HRConflict(f"{employee.number}: deductions are more than the pay.",
                         "negative_net")  # fmt: skip
    return Payslip(run=run, employee=employee, compensation=comp, days_employed=employed,
                   base_pay=base_pay, earnings=earnings, deductions=deductions,
                   unpaid_leave_days=unpaid_days, unpaid_leave=unpaid,
                   commission_sales=sales, commission=commission, net=net,
                   lines=lines)  # fmt: skip


def _calculate(run: PayrollRun, user: Any) -> PayrollRun:
    start, end = datetime.date(run.year, run.month, 1), _month_end(run.year, run.month)
    run.payslips.all().delete()
    employees = Employee.objects.filter(
        Q(end_date__isnull=True) | Q(end_date__gte=start),
        organization_id=run.organization_id, hire_date__lte=end,
    ).order_by("number")  # fmt: skip
    slips, skipped = [], []
    for employee in employees:
        comp = employee.pay.filter(starts_on__lte=end).order_by("-starts_on").first()
        if comp is None:
            skipped.append({"employee": employee.number, "name": employee.full_name,
                            "reason": "No pay terms"})  # fmt: skip
            continue
        slips.append(_payslip(run, employee, comp))
    Payslip.objects.bulk_create(slips)
    run.total_net = sum((s.net for s in slips), ZERO)
    run.skipped, run.prepared_by, run.calculated_at = skipped, user, timezone.now()
    run.save()
    return run


def create_run(*, user: Any, year: int, month: int, days_basis: int = 30,
               request: Any = None) -> PayrollRun:  # fmt: skip
    _require(user, "payroll.manage")
    if not (1 <= month <= 12) or not (2000 <= year <= 2100):
        raise HRError("Choose a month.", "invalid_period")
    if not (28 <= days_basis <= 31):
        raise HRError("The day basis is between 28 and 31.", "invalid_days_basis")
    if datetime.date(year, month, 1) > business_today():
        raise HRError("Pay is recorded for this month or earlier.", "future_period")
    with transaction.atomic():
        if PayrollRun.objects.filter(organization_id=user.organization_id, year=year,
                                     month=month).exists():  # fmt: skip
            raise HRConflict("That month already has a payroll run.", "duplicate_period")
        run = PayrollRun.objects.create(
            organization_id=user.organization_id, year=year, month=month,
            number=f"PAY-{year}-{month:02d}", days_basis=days_basis, prepared_by=user,
            calculated_at=timezone.now(),
        )  # fmt: skip
        _calculate(run, user)
        _audit("payroll.calculated", run, user, request, number=run.number)
    return run


def recalculate(run: PayrollRun, *, user: Any, request: Any = None) -> PayrollRun:
    _require(user, "payroll.manage")
    with transaction.atomic():
        run = PayrollRun.objects.select_for_update().get(pk=run.pk)
        if run.status != RunStatus.DRAFT:
            raise HRConflict("An approved run cannot change.", "run_approved")
        _calculate(run, user)
        _audit("payroll.calculated", run, user, request, number=run.number)
    return run


def approve_run(run: PayrollRun, *, user: Any, request: Any = None) -> PayrollRun:
    _require(user, "payroll.approve")
    with transaction.atomic():
        run = PayrollRun.objects.select_for_update().get(pk=run.pk)
        if run.status != RunStatus.DRAFT:
            raise HRConflict("This run is already approved.", "run_approved")
        if run.prepared_by_id == user.pk:
            raise HRConflict("Someone other than the person who calculated it approves.",
                             "same_person")  # fmt: skip
        run.status, run.approved_by, run.approved_at = RunStatus.APPROVED, user, timezone.now()
        run.save(update_fields=["status", "approved_by", "approved_at", "updated_at"])
        _audit("payroll.approved", run, user, request, number=run.number)
    return run
