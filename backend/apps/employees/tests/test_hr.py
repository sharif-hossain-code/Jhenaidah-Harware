"""Phase 9: employee records, shifts, attendance, leave and payroll records. Employee
data is restricted by role; payroll is a record, never presented as statutory."""

import datetime
import re
from decimal import Decimal as D

import pytest
from django.utils import timezone

from apps.accounting.posting import business_today
from apps.audit.models import AuditEvent
from apps.core.decimals import q_money
from apps.sales.tests.helpers import cash, checkout, line

pytestmark = pytest.mark.django_db
EMP = "/api/v1/employees/"
TODAY = business_today()
MONTH_START = TODAY.replace(day=1)
HIRED = (MONTH_START - datetime.timedelta(days=1)).replace(day=1)


@pytest.fixture
def hr(make_user, role, client_for):
    return client_for(make_user("hr", (role("HR Manager"), None)))


@pytest.fixture
def accountant(make_user, role, client_for):
    return client_for(make_user("acct", (role("Accountant"), None)))


@pytest.fixture
def hire(hr):
    def _hire(name: str, branch, **extra) -> dict:
        body = {"full_name": name, "job_title": "Storekeeper", "hire_date": HIRED.isoformat(),
                "branch": str(branch.pk), **extra}  # fmt: skip
        r = hr.post(EMP, body, format="json")
        assert r.status_code == 201, r.content
        return r.json()

    return _hire


def error(r):
    return r.json()["error"]["code"]


def at(day: datetime.date, hour: int) -> str:
    tz = timezone.get_current_timezone()
    return datetime.datetime.combine(day, datetime.time(hour), tzinfo=tz).isoformat()


def test_employee_data_is_restricted_by_role(
    hr, accountant, hire, branch_a, branch_b, manager, manager_b, cashier, client_for,
):  # fmt: skip
    a = hire("Karim Store", branch_a, national_id="28400000001", bank_iban="QA00QNBA0001")
    b = hire("Bilal Yard", branch_b)
    assert a["number"] == "EMP-0001" and a["national_id"] == "28400000001"
    mgr, mgr_b = client_for(manager), client_for(manager_b)
    # A branch manager sees the branch's staff, without personal details.
    rows = mgr.get(EMP).json()["results"]
    assert [r["number"] for r in rows] == ["EMP-0001"] and "national_id" not in rows[0]
    one = mgr.get(f"{EMP}{a['id']}/").json()
    assert "bank_iban" not in one and one["branches"][0]["branch_code"] == "A"
    assert mgr.get(f"{EMP}{b['id']}/").status_code == 404
    # Cashiers see no employees; branch managers do not add or edit them.
    assert client_for(cashier).get(EMP).status_code == 403
    assert (
        mgr.post(
            EMP,
            {
                "full_name": "X",
                "job_title": "Y",
                "hire_date": "2026-01-01",
                "branch": str(branch_a.pk),
            },
            format="json",
        ).status_code
        == 403
    )
    assert mgr.patch(f"{EMP}{a['id']}/", {"job_title": "Boss"}, format="json").status_code == 403
    # HR sees personal details but not pay; the accountant sees pay.
    assert hr.get(f"{EMP}{a['id']}/").json()["national_id"] == "28400000001"
    assert hr.get(f"{EMP}{a['id']}/pay/").status_code == 403
    assert accountant.get(f"{EMP}{a['id']}/pay/").json() == []
    assert "national_id" not in accountant.get(f"{EMP}{a['id']}/").json()
    # Edits are audited by field name only: the values stay out of the log.
    r = hr.patch(f"{EMP}{a['id']}/", {"bank_iban": "QA00QNBA9999"}, format="json")
    assert r.status_code == 200 and r.json()["bank_iban"] == "QA00QNBA9999"
    event = AuditEvent.objects.get(action="employee.updated")
    assert event.metadata["fields"] == ["bank_iban"] and "QA00QNBA9999" not in str(event.metadata)
    # Moving the employee to branch B from today moves who can see them.
    moved = hr.post(
        f"{EMP}{a['id']}/assign/",
        {"branch": str(branch_b.pk), "starts_on": TODAY.isoformat()},
        format="json",
    )
    assert moved.status_code == 201, moved.content
    assert mgr.get(EMP).json()["results"] == []
    assert {r["number"] for r in mgr_b.get(EMP).json()["results"]} == {"EMP-0001", "EMP-0002"}
    left = hr.post(f"{EMP}{b['id']}/left/", {"end_date": TODAY.isoformat()}, format="json")
    assert left.json()["status"] == "left"
    for action in ("created", "updated", "assigned", "left"):
        assert AuditEvent.objects.filter(action=f"employee.{action}").exists()


def test_shifts_attendance_and_leave(
    hr, hire, branch_a, manager, manager_b, cashier, client_for,
):  # fmt: skip
    emp = hire("Karim Store", branch_a)
    mgr, mgr_b = client_for(manager), client_for(manager_b)
    tomorrow = TODAY + datetime.timedelta(days=1)
    shift = {"employee": emp["id"], "branch": str(branch_a.pk), "starts_at": at(tomorrow, 8),
             "ends_at": at(tomorrow, 16)}  # fmt: skip
    r = mgr.post("/api/v1/shifts/", shift, format="json")
    assert r.status_code == 201, r.content
    clash = mgr.post("/api/v1/shifts/", {**shift, "starts_at": at(tomorrow, 12),
                                         "ends_at": at(tomorrow, 20)}, format="json")  # fmt: skip
    assert clash.status_code == 409 and error(clash) == "shift_overlap"
    assert client_for(cashier).post("/api/v1/shifts/", shift, format="json").status_code == 403
    assert mgr_b.post("/api/v1/shifts/", shift, format="json").status_code == 403
    assert mgr_b.get("/api/v1/shifts/").json()["results"] == []
    assert mgr.delete(f"/api/v1/shifts/{r.json()['id']}/").status_code == 204

    day = {"employee": emp["id"], "branch": str(branch_a.pk), "date": TODAY.isoformat(),
           "status": "present", "check_in": at(TODAY, 7)}  # fmt: skip
    first = mgr.post("/api/v1/attendance/", day, format="json")
    assert first.status_code == 201, first.content
    again = {**day, "check_out": at(TODAY, 15)}
    assert error(mgr.post("/api/v1/attendance/", again, format="json")) == "reason_required"
    fixed = mgr.post("/api/v1/attendance/", {**again, "reason": "Forgot to clock out"},
                     format="json")  # fmt: skip
    assert fixed.status_code == 200 and fixed.json()["worked_minutes"] == 480
    event = AuditEvent.objects.get(action="attendance.corrected")
    assert event.metadata["before"]["check_out"] is None and event.metadata["after"]["check_out"]
    future = {**day, "date": tomorrow.isoformat()}
    assert error(mgr.post("/api/v1/attendance/", future, format="json")) == "future_date"
    assert mgr_b.get("/api/v1/attendance/").json()["results"] == []

    unpaid = hr.post("/api/v1/leave-types/", {"code": "UNPAID", "name": "Unpaid leave",
                                              "paid": False}, format="json").json()  # fmt: skip
    ask = {
        "employee": emp["id"],
        "leave_type": unpaid["id"],
        "starts_on": (TODAY + datetime.timedelta(days=10)).isoformat(),
        "ends_on": (TODAY + datetime.timedelta(days=11)).isoformat(),
        "reason": "Family",
    }
    r = mgr.post("/api/v1/leave-requests/", ask, format="json")
    assert r.status_code == 201, r.content
    leave = r.json()
    assert (leave["days"], leave["status"], leave["number"][:3]) == (2, "requested", "LV-")
    assert re.fullmatch(r"LV-\d{6}", leave["number"])
    overlap = mgr.post("/api/v1/leave-requests/", ask, format="json")
    assert overlap.status_code == 409 and error(overlap) == "leave_overlap"
    url = f"/api/v1/leave-requests/{leave['id']}/"
    assert mgr.post(f"{url}approve/").status_code == 403
    assert hr.post(f"{url}approve/").json()["status"] == "approved"
    # Approved leave only HR cancels.
    assert mgr.post(f"{url}cancel/").status_code == 403
    assert hr.post(f"{url}reject/", {"note": "Too late"}).status_code == 409
    for action in ("shift.created", "shift.removed", "attendance.recorded", "leave.requested",
                   "leave.approved"):  # fmt: skip
        assert AuditEvent.objects.filter(action=action).exists()


def test_payroll_records_are_configurable_not_statutory_and_need_a_second_person(
    hr, accountant, hire, branch_a, cashier, manager, owner, client_for, till, register_a,
    materials, stock_in, warehouse_a,
):  # fmt: skip
    emp = hire("Cashier One", branch_a, user=cashier.pk)
    hire("New Starter", branch_a)  # no pay terms yet: listed as skipped
    housing = accountant.post(
        "/api/v1/pay-components/",
        {"code": "HOUSING", "name": "Housing", "kind": "earning"},
        format="json",
    )
    loan = accountant.post(
        "/api/v1/pay-components/",
        {"code": "LOAN", "name": "Loan", "kind": "deduction"},
        format="json",
    )
    assert housing.status_code == 201, housing.content
    pay = {"starts_on": HIRED.isoformat(), "base_salary": "3000.00", "commission_rate": "2.00",
           "lines": [{"component": housing.json()["id"], "amount": "500.00"},
                     {"component": loan.json()["id"], "amount": "100.00"}]}  # fmt: skip
    assert hr.post(f"{EMP}{emp['id']}/set-pay/", pay, format="json").status_code == 403
    r = accountant.post(f"{EMP}{emp['id']}/set-pay/", pay, format="json")
    assert r.status_code == 201, r.content
    assert "3000" not in str(AuditEvent.objects.get(action="compensation.set").metadata)
    assert client_for(manager).get(f"{EMP}{emp['id']}/pay/").status_code == 403

    # The cashier sells; 2 % of the sale is commission.
    stock_in(materials["cement"], warehouse_a, "10", "14")
    client, session = till(cashier, register_a)
    cart = [line(materials["cement"], "2")]
    total = client.post("/api/v1/sales/quote/", {"session": session["id"], "lines": cart},
                        format="json").json()["total"]  # fmt: skip
    assert checkout(client, session, cart, [cash(total)]).status_code == 201
    # Two days of unpaid leave this month, approved by HR.
    unpaid = hr.post("/api/v1/leave-types/", {"code": "UNPAID", "name": "Unpaid",
                                              "paid": False}, format="json").json()  # fmt: skip
    leave = (
        client_for(manager)
        .post(
            "/api/v1/leave-requests/",
            {
                "employee": emp["id"],
                "leave_type": unpaid["id"],
                "starts_on": MONTH_START.isoformat(),
                "ends_on": (MONTH_START + datetime.timedelta(days=1)).isoformat(),
            },
            format="json",
        )
        .json()
    )
    hr.post(f"/api/v1/leave-requests/{leave['id']}/approve/")

    runs = "/api/v1/payroll-runs/"
    period = {"year": TODAY.year, "month": TODAY.month}
    assert hr.post(runs, period, format="json").status_code == 403
    r = accountant.post(runs, period, format="json")
    assert r.status_code == 201, r.content
    run = r.json()
    assert run["statutory"] is False and "not statutory payroll" in run["disclaimer"]
    assert [s["name"] for s in run["skipped"]] == ["New Starter"]
    slip = run["payslips"][0]
    commission = q_money(D(total) * 2 / 100)
    assert (D(slip["base_pay"]), D(slip["earnings"]), D(slip["deductions"])) == (D(3000), D(500),
                                                                               D(100))  # fmt: skip
    assert (slip["unpaid_leave_days"], D(slip["unpaid_leave"])) == (2, D(200))
    assert (D(slip["commission_sales"]), D(slip["commission"])) == (D(total), commission)
    assert D(slip["net"]) == D(3000) + D(500) - D(100) - D(200) + commission
    assert [x["code"] for x in slip["lines"]] == ["BASE", "HOUSING", "LOAN", "UNPAID", "COMM"]
    dup = accountant.post(runs, period, format="json")
    assert dup.status_code == 409 and error(dup) == "duplicate_period"
    nxt = TODAY.replace(day=28) + datetime.timedelta(days=5)
    future = accountant.post(runs, {"year": nxt.year, "month": nxt.month}, format="json")
    assert error(future) == "future_period"

    # Approval needs payroll.approve and someone other than whoever last calculated it.
    url = f"{runs}{run['id']}/"
    assert accountant.post(f"{url}approve/").status_code == 403
    boss = client_for(owner)
    assert boss.post(f"{url}recalculate/").status_code == 200
    same = boss.post(f"{url}approve/")
    assert same.status_code == 409 and error(same) == "same_person"
    accountant.post(f"{url}recalculate/")
    done = boss.post(f"{url}approve/")
    assert done.status_code == 200 and done.json()["status"] == "approved"
    assert accountant.post(f"{url}recalculate/").status_code == 409
    late = accountant.post(f"{EMP}{emp['id']}/set-pay/", {**pay, "starts_on": TODAY.isoformat()},
                           format="json")  # fmt: skip
    assert late.status_code == 409 and error(late) == "period_approved"
    # Only payroll staff see the runs.
    assert client_for(manager).get(runs).status_code == 403
    assert hr.get(runs).status_code == 403
    assert AuditEvent.objects.filter(action="payroll.approved").exists()
