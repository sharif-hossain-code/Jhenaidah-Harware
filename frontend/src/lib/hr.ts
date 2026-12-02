/** Employees, shifts, attendance, leave and payroll records (Phase 9). */

export type BranchLink = {
  id: string;
  branch: string;
  branch_code: string;
  branch_name: string;
  primary: boolean;
  starts_on: string;
  ends_on: string | null;
};

export type Employee = {
  id: string;
  number: string;
  full_name: string;
  full_name_ar: string;
  job_title: string;
  department: string | null;
  department_name: string | null;
  phone: string;
  email: string;
  hire_date: string;
  end_date: string | null;
  status: "active" | "left";
  status_label: string;
  user: number | null;
  username: string | null;
  branches: BranchLink[];
  // Only for employees.manage:
  national_id?: string;
  nationality?: string;
  date_of_birth?: string | null;
  bank_iban?: string;
  emergency_contact?: string;
};

export type Shift = {
  id: string;
  employee: string;
  employee_number: string;
  employee_name: string;
  branch: string;
  branch_code: string;
  starts_at: string;
  ends_at: string;
  note: string;
};

export type AttendanceStatus = "present" | "absent" | "leave" | "off";

export type Attendance = {
  id: string;
  employee: string;
  employee_number: string;
  employee_name: string;
  branch: string;
  branch_code: string;
  date: string;
  status: AttendanceStatus;
  status_label: string;
  check_in: string | null;
  check_out: string | null;
  worked_minutes: number | null;
  note: string;
  recorded_by_name: string | null;
  updated_at: string;
};

export type LeaveType = {
  id: string;
  code: string;
  name: string;
  paid: boolean;
  is_active: boolean;
};

export type LeaveRequest = {
  id: string;
  number: string;
  employee: string;
  employee_number: string;
  employee_name: string;
  branch_code: string;
  leave_type: string;
  leave_type_name: string;
  paid: boolean;
  starts_on: string;
  ends_on: string;
  days: number;
  reason: string;
  status: "requested" | "approved" | "rejected" | "cancelled";
  status_label: string;
  decision_note: string;
  decided_by_name: string | null;
  created_by_name: string | null;
};

export type PayComponent = {
  id: string;
  code: string;
  name: string;
  kind: "earning" | "deduction";
  kind_label: string;
  is_active: boolean;
};

export type Compensation = {
  id: string;
  starts_on: string;
  base_salary: string;
  commission_rate: string;
  note: string;
  lines: {
    component: string;
    code: string;
    name: string;
    kind: string;
    amount: string;
  }[];
  created_by_name: string | null;
  created_at: string;
};

export type PayslipLine = {
  code: string;
  name: string;
  kind: string;
  amount: string;
  detail: string;
};

export type Payslip = {
  id: string;
  employee: string;
  employee_number: string;
  employee_name: string;
  days_employed: number;
  base_pay: string;
  earnings: string;
  deductions: string;
  unpaid_leave_days: number;
  unpaid_leave: string;
  commission_sales: string;
  commission: string;
  net: string;
  lines: PayslipLine[];
};

export type PayrollRun = {
  id: string;
  number: string;
  year: number;
  month: number;
  days_basis: number;
  status: "draft" | "approved";
  status_label: string;
  total_net: string;
  employees: number;
  skipped: { employee: string; name: string; reason: string }[];
  prepared_by_name: string | null;
  calculated_at: string;
  approved_by_name: string | null;
  approved_at: string | null;
  statutory: false;
  disclaimer: string;
  payslips?: Payslip[];
};

export const ATTENDANCE_STATUSES: [AttendanceStatus, string][] = [
  ["present", "Present"],
  ["absent", "Absent"],
  ["leave", "On leave"],
  ["off", "Day off"],
];

/** Qatar keeps UTC+3 all year, so a local date and time is that instant. */
export function qatarInstant(date: string, time: string): string {
  return `${date}T${time}:00+03:00`;
}

/** "08:05" in Qatar time from an ISO instant. */
export function qatarTime(iso: string | null): string {
  if (!iso) return "";
  return new Intl.DateTimeFormat("en-GB", {
    timeZone: "Asia/Qatar",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).format(new Date(iso));
}

/** 480 → "8 h", 455 → "7 h 35 min". */
export function workedLabel(minutes: number | null): string {
  if (minutes === null) return "";
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  return m ? `${h} h ${m} min` : `${h} h`;
}

/** Calendar days from start to end, both included (0 when the end is before the start). */
export function leaveDays(start: string, end: string): number {
  if (!start || !end) return 0;
  const days =
    (Date.parse(`${end}T00:00:00Z`) - Date.parse(`${start}T00:00:00Z`)) /
    86_400_000;
  return days >= 0 ? days + 1 : 0;
}

export function leaveActions(
  leave: Pick<LeaveRequest, "status">,
  can: { manage: boolean; decide: boolean },
): ("approve" | "reject" | "cancel")[] {
  if (leave.status === "requested") {
    return [
      ...(can.decide ? (["approve", "reject"] as const) : []),
      ...(can.manage || can.decide ? (["cancel"] as const) : []),
    ];
  }
  if (leave.status === "approved" && can.decide) return ["cancel"];
  return [];
}

export function monthLabel(year: number, month: number): string {
  return new Intl.DateTimeFormat("en-GB", {
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  }).format(new Date(Date.UTC(year, month - 1, 1)));
}

export function currentBranch(
  e: Pick<Employee, "branches">,
): BranchLink | undefined {
  return e.branches.find((b) => b.primary) ?? e.branches[0];
}
