"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import {
  Button,
  Card,
  EmptyState,
  ErrorNotice,
  Field,
  Input,
  Loading,
  PageHeader,
  Select,
  Table,
  Td,
} from "@/components/ui";
import { api, type Paginated } from "@/lib/api";
import { useBranches } from "@/lib/catalog";
import { qatarToday } from "@/lib/delivery";
import {
  ATTENDANCE_STATUSES,
  qatarInstant,
  qatarTime,
  workedLabel,
  type Attendance,
  type AttendanceStatus,
  type Employee,
  type Shift,
} from "@/lib/hr";
import { canInBranch } from "@/lib/permissions";
import { useMe } from "@/lib/session";

function addDays(day: string, n: number): string {
  const d = new Date(`${day}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
}

export default function AttendancePage() {
  const { data: me } = useMe();
  const branches = useBranches();
  const [branch, setBranch] = useState("");
  const [day, setDay] = useState(qatarToday());
  const chosen = branch || branches.data?.[0]?.id || "";
  const manage = canInBranch(me, "attendance.manage", chosen);
  const staff = useQuery({
    queryKey: ["employees", "branch", chosen],
    queryFn: () =>
      api<Paginated<Employee>>("/employees/", {
        params: { branch: chosen, status: "active" },
      }),
    enabled: chosen !== "",
  });
  const days = useQuery({
    queryKey: ["attendance", chosen, day],
    queryFn: () =>
      api<Paginated<Attendance>>("/attendance/", {
        params: { branch: chosen, date_from: day, date_to: day },
      }),
    enabled: chosen !== "",
  });
  const byEmployee = new Map(
    (days.data?.results ?? []).map((a) => [a.employee, a]),
  );
  return (
    <>
      <PageHeader
        title="Attendance and shifts"
        description="Each branch records who came in, when, and plans the coming shifts. Correcting a day needs a reason and is kept in the audit log."
      />
      <div className="mb-4 flex flex-wrap items-end gap-3">
        <Field label="Branch" htmlFor="att-branch">
          <Select
            id="att-branch"
            value={chosen}
            onChange={(e) => setBranch(e.target.value)}
          >
            {(branches.data ?? []).map((b) => (
              <option key={b.id} value={b.id}>
                {b.code} · {b.name}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Day" htmlFor="att-day">
          <Input
            id="att-day"
            type="date"
            value={day}
            max={qatarToday()}
            onChange={(e) => setDay(e.target.value)}
          />
        </Field>
      </div>
      <Card title={`Attendance on ${day}`}>
        {staff.isPending || days.isPending ? (
          <Loading />
        ) : staff.error || days.error ? (
          <ErrorNotice error={staff.error ?? days.error} />
        ) : staff.data.results.length === 0 ? (
          <EmptyState>No one works in this branch.</EmptyState>
        ) : (
          <Table
            head={[
              "Employee",
              "Status",
              "In",
              "Out",
              "Worked",
              manage ? "Record" : "",
            ]}
          >
            {staff.data.results.map((e) => {
              const row = byEmployee.get(e.id);
              return (
                <tr key={e.id}>
                  <Td>
                    {e.full_name}
                    <span className="block font-mono text-xs text-muted">
                      {e.number}
                    </span>
                  </Td>
                  <Td className="text-xs">
                    <span data-testid={`attendance-${e.number}`}>
                      {row?.status_label ?? "Not recorded"}
                    </span>
                  </Td>
                  <Td className="text-xs">
                    {qatarTime(row?.check_in ?? null)}
                  </Td>
                  <Td className="text-xs">
                    {qatarTime(row?.check_out ?? null)}
                  </Td>
                  <Td className="text-xs">
                    {workedLabel(row?.worked_minutes ?? null)}
                  </Td>
                  <Td>
                    {manage ? (
                      <RecordDay
                        employee={e}
                        branch={chosen}
                        day={day}
                        existing={row}
                      />
                    ) : null}
                  </Td>
                </tr>
              );
            })}
          </Table>
        )}
      </Card>
      <div className="mt-6">
        <Shifts
          branch={chosen}
          from={day}
          manage={manage}
          staff={staff.data?.results ?? []}
        />
      </div>
    </>
  );
}

function RecordDay({
  employee,
  branch,
  day,
  existing,
}: {
  employee: Employee;
  branch: string;
  day: string;
  existing?: Attendance;
}) {
  const client = useQueryClient();
  const [open, setOpen] = useState(false);
  const [status, setStatus] = useState<AttendanceStatus>(
    existing?.status ?? "present",
  );
  const [checkIn, setCheckIn] = useState(
    qatarTime(existing?.check_in ?? null) || "08:00",
  );
  const [checkOut, setCheckOut] = useState(
    qatarTime(existing?.check_out ?? null),
  );
  const [reason, setReason] = useState("");
  const save = useMutation({
    mutationFn: () =>
      api<Attendance>("/attendance/", {
        method: "POST",
        body: {
          employee: employee.id,
          branch,
          date: day,
          status,
          check_in: status === "present" ? qatarInstant(day, checkIn) : null,
          check_out:
            status === "present" && checkOut
              ? qatarInstant(day, checkOut)
              : null,
          reason,
        },
      }),
    onSuccess: () => {
      setOpen(false);
      setReason("");
      client.invalidateQueries({ queryKey: ["attendance"] });
    },
  });
  if (!open) {
    return (
      <Button variant="ghost" onClick={() => setOpen(true)}>
        {existing ? `Correct ${employee.number}` : `Record ${employee.number}`}
      </Button>
    );
  }
  const valid =
    (status !== "present" || checkIn) && (!existing || reason.trim());
  return (
    <div className="flex flex-wrap items-end gap-2">
      <Field label="Status" htmlFor={`st-${employee.id}`}>
        <Select
          id={`st-${employee.id}`}
          value={status}
          onChange={(e) => setStatus(e.target.value as AttendanceStatus)}
        >
          {ATTENDANCE_STATUSES.map(([v, label]) => (
            <option key={v} value={v}>
              {label}
            </option>
          ))}
        </Select>
      </Field>
      {status === "present" ? (
        <>
          <Field label="In" htmlFor={`in-${employee.id}`}>
            <Input
              id={`in-${employee.id}`}
              type="time"
              value={checkIn}
              onChange={(e) => setCheckIn(e.target.value)}
            />
          </Field>
          <Field label="Out" htmlFor={`out-${employee.id}`}>
            <Input
              id={`out-${employee.id}`}
              type="time"
              value={checkOut}
              onChange={(e) => setCheckOut(e.target.value)}
            />
          </Field>
        </>
      ) : null}
      {existing ? (
        <Field label="Why the correction" htmlFor={`why-${employee.id}`}>
          <Input
            id={`why-${employee.id}`}
            value={reason}
            onChange={(e) => setReason(e.target.value)}
          />
        </Field>
      ) : null}
      <Button disabled={!valid || save.isPending} onClick={() => save.mutate()}>
        Save
      </Button>
      <Button variant="secondary" onClick={() => setOpen(false)}>
        Back
      </Button>
      <ErrorNotice error={save.error} />
    </div>
  );
}

function Shifts({
  branch,
  from,
  manage,
  staff,
}: {
  branch: string;
  from: string;
  manage: boolean;
  staff: Employee[];
}) {
  const client = useQueryClient();
  const to = addDays(from, 6);
  const shifts = useQuery({
    queryKey: ["shifts", branch, from],
    queryFn: () =>
      api<Paginated<Shift>>("/shifts/", {
        params: { branch, date_from: from, date_to: to },
      }),
    enabled: branch !== "",
  });
  const [employee, setEmployee] = useState("");
  const [day, setDay] = useState(addDays(qatarToday(), 1));
  const [start, setStart] = useState("08:00");
  const [end, setEnd] = useState("16:00");
  const refresh = () => client.invalidateQueries({ queryKey: ["shifts"] });
  const add = useMutation({
    mutationFn: () => {
      const endDay = end <= start ? addDays(day, 1) : day; // a night shift ends the next day
      return api("/shifts/", {
        method: "POST",
        body: {
          employee,
          branch,
          starts_at: qatarInstant(day, start),
          ends_at: qatarInstant(endDay, end),
        },
      });
    },
    onSuccess: refresh,
  });
  const remove = useMutation({
    mutationFn: (id: string) => api(`/shifts/${id}/`, { method: "DELETE" }),
    onSuccess: refresh,
  });
  return (
    <Card title={`Shifts from ${from} to ${to}`}>
      {shifts.isPending ? (
        <Loading />
      ) : shifts.error ? (
        <ErrorNotice error={shifts.error} />
      ) : shifts.data.results.length === 0 ? (
        <EmptyState>No shifts planned.</EmptyState>
      ) : (
        <Table head={["Employee", "Day", "From", "To", ""]}>
          {shifts.data.results.map((s) => (
            <tr key={s.id}>
              <Td>{s.employee_name}</Td>
              <Td className="text-xs">{s.starts_at.slice(0, 10)}</Td>
              <Td className="text-xs">{qatarTime(s.starts_at)}</Td>
              <Td className="text-xs">{qatarTime(s.ends_at)}</Td>
              <Td className="text-right">
                {manage && new Date(s.starts_at) > new Date() ? (
                  <Button
                    variant="ghost"
                    disabled={remove.isPending}
                    onClick={() => remove.mutate(s.id)}
                  >
                    Remove
                  </Button>
                ) : null}
              </Td>
            </tr>
          ))}
        </Table>
      )}
      <ErrorNotice error={remove.error} />
      {manage ? (
        <div className="mt-4 flex flex-wrap items-end gap-2">
          <Field label="Employee" htmlFor="shift-employee">
            <Select
              id="shift-employee"
              value={employee}
              onChange={(e) => setEmployee(e.target.value)}
            >
              <option value="">Choose</option>
              {staff.map((e) => (
                <option key={e.id} value={e.id}>
                  {e.number} · {e.full_name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Day" htmlFor="shift-day">
            <Input
              id="shift-day"
              type="date"
              value={day}
              onChange={(e) => setDay(e.target.value)}
            />
          </Field>
          <Field label="Starts" htmlFor="shift-start">
            <Input
              id="shift-start"
              type="time"
              value={start}
              onChange={(e) => setStart(e.target.value)}
            />
          </Field>
          <Field label="Ends" htmlFor="shift-end">
            <Input
              id="shift-end"
              type="time"
              value={end}
              onChange={(e) => setEnd(e.target.value)}
            />
          </Field>
          <Button
            disabled={!employee || !day || add.isPending}
            onClick={() => add.mutate()}
          >
            Add shift
          </Button>
          <ErrorNotice error={add.error} />
        </div>
      ) : null}
    </Card>
  );
}
