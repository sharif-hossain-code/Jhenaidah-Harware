"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { Pager, usePageInRange } from "@/components/erp/pager";
import { StatusBadge } from "@/components/inventory/parts";
import {
  Badge,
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
import { qatarToday } from "@/lib/delivery";
import {
  leaveActions,
  leaveDays,
  type Employee,
  type LeaveRequest,
  type LeaveType,
} from "@/lib/hr";
import { canAnywhere, canOrganizationWide } from "@/lib/permissions";
import { useMe } from "@/lib/session";
import { useUrlPage, useUrlState } from "@/lib/url-state";

export default function LeavePage() {
  const { data: me } = useMe();
  const [status, setStatus] = useUrlState("status", "requested");
  const [page, setPage] = useUrlPage();
  const params: Record<string, string> = { page: String(page) };
  if (status) params.status = status;
  const list = useQuery({ placeholderData: keepPreviousData,
    queryKey: ["leave-requests", params],
    queryFn: () => api<Paginated<LeaveRequest>>("/leave-requests/", { params }),
  });
  usePageInRange(list, page, setPage);
  const types = useQuery({
    queryKey: ["leave-types"],
    queryFn: () =>
      api<Paginated<LeaveType>>("/leave-types/").then((p) => p.results),
  });
  const can = {
    manage: canAnywhere(me, "attendance.manage"),
    decide: canOrganizationWide(me, "employees.manage"),
  };
  return (
    <>
      <PageHeader
        title="Leave"
        description="Branches ask for leave for their staff; HR approves or refuses it. Approved unpaid leave reduces that month's payroll record."
      />
      <div className="grid gap-6 lg:grid-cols-2">
        {can.manage ? <NewLeave types={types.data ?? []} /> : null}
        {can.decide ? <LeaveTypes types={types.data ?? []} /> : null}
      </div>
      <div className="mt-6">
        <Card title="Leave requests">
          <div className="mb-3">
            <Field label="Status" htmlFor="leave-status">
              <Select
                id="leave-status"
                value={status}
                onChange={(e) => {
                  setStatus(e.target.value);
                  setPage(1);
                }}
              >
                <option value="requested">Waiting for approval</option>
                <option value="approved">Approved</option>
                <option value="rejected">Rejected</option>
                <option value="cancelled">Cancelled</option>
                <option value="">All</option>
              </Select>
            </Field>
          </div>
          {list.isPending ? (
            <Loading />
          ) : list.error ? (
            <ErrorNotice error={list.error} />
          ) : list.data.results.length === 0 ? (
            <EmptyState>No leave requests.</EmptyState>
          ) : (
            <>
              <Table stale={list.isPlaceholderData}
                head={["Request", "Employee", "Leave", "Days", "Status", ""]}
              >
                {list.data.results.map((l) => (
                  <tr key={l.id}>
                    <Td className="font-mono text-xs">{l.number}</Td>
                    <Td>
                      {l.employee_name}
                      <span className="block text-xs text-muted">
                        {l.employee_number} · {l.branch_code}
                      </span>
                    </Td>
                    <Td className="text-xs">
                      {l.leave_type_name}{" "}
                      {l.paid ? null : <Badge tone="info">Unpaid</Badge>}
                      <span className="block text-muted">
                        {l.starts_on} to {l.ends_on}
                      </span>
                      {l.reason ? (
                        <span className="block text-muted">{l.reason}</span>
                      ) : null}
                    </Td>
                    <Td>{l.days}</Td>
                    <Td>
                      <StatusBadge status={l.status} label={l.status_label} />
                      {l.decision_note ? (
                        <span className="block text-xs text-muted">
                          {l.decision_note}
                        </span>
                      ) : null}
                    </Td>
                    <Td className="text-right">
                      <Decide leave={l} actions={leaveActions(l, can)} />
                    </Td>
                  </tr>
                ))}
              </Table>
              <Pager page={page} count={list.data.count} onChange={setPage} />
            </>
          )}
        </Card>
      </div>
    </>
  );
}

const LABELS = {
  approve: "Approve",
  reject: "Refuse",
  cancel: "Cancel",
} as const;

function Decide({
  leave,
  actions,
}: {
  leave: LeaveRequest;
  actions: ("approve" | "reject" | "cancel")[];
}) {
  const client = useQueryClient();
  const [asking, setAsking] = useState<"approve" | "reject" | "cancel" | null>(
    null,
  );
  const [note, setNote] = useState("");
  const step = useMutation({
    mutationFn: (name: string) =>
      api(`/leave-requests/${leave.id}/${name}/`, {
        method: "POST",
        body: { note },
      }),
    onSuccess: () => {
      setAsking(null);
      setNote("");
      client.invalidateQueries({ queryKey: ["leave-requests"] });
    },
  });
  if (actions.length === 0) return null;
  if (!asking) {
    return (
      <div className="flex justify-end gap-1">
        {actions.map((a) => (
          <Button
            key={a}
            variant={a === "approve" ? "primary" : "secondary"}
            onClick={() => setAsking(a)}
          >
            {LABELS[a]} {leave.number}
          </Button>
        ))}
      </div>
    );
  }
  return (
    <div className="flex flex-wrap items-end justify-end gap-2">
      <Field
        label={asking === "reject" ? "Why is it refused?" : "Note (optional)"}
        htmlFor={`note-${leave.id}`}
      >
        <Input
          id={`note-${leave.id}`}
          value={note}
          onChange={(e) => setNote(e.target.value)}
          autoFocus
        />
      </Field>
      <Button
        disabled={step.isPending || (asking === "reject" && !note.trim())}
        onClick={() => step.mutate(asking)}
      >
        {LABELS[asking]}
      </Button>
      <Button variant="secondary" onClick={() => setAsking(null)}>
        Back
      </Button>
      <ErrorNotice error={step.error} />
    </div>
  );
}

function NewLeave({ types }: { types: LeaveType[] }) {
  const client = useQueryClient();
  const staff = useQuery({
    queryKey: ["employees", "active"],
    queryFn: () =>
      api<Paginated<Employee>>("/employees/", { params: { status: "active" } }),
  });
  const [form, setForm] = useState({
    employee: "",
    leave_type: "",
    starts_on: qatarToday(),
    ends_on: qatarToday(),
    reason: "",
  });
  const set = (k: keyof typeof form) => (e: { target: { value: string } }) =>
    setForm((f) => ({ ...f, [k]: e.target.value }));
  const days = leaveDays(form.starts_on, form.ends_on);
  const create = useMutation({
    mutationFn: () => api("/leave-requests/", { method: "POST", body: form }),
    onSuccess: () => {
      setForm((f) => ({ ...f, employee: "", reason: "" }));
      client.invalidateQueries({ queryKey: ["leave-requests"] });
    },
  });
  return (
    <Card title="Ask for leave">
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Employee" htmlFor="leave-employee">
          <Select
            id="leave-employee"
            value={form.employee}
            onChange={set("employee")}
          >
            <option value="">Choose</option>
            {(staff.data?.results ?? []).map((e) => (
              <option key={e.id} value={e.id}>
                {e.number} · {e.full_name}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Type" htmlFor="leave-type">
          <Select
            id="leave-type"
            value={form.leave_type}
            onChange={set("leave_type")}
          >
            <option value="">Choose</option>
            {types
              .filter((t) => t.is_active)
              .map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name}
                  {t.paid ? "" : " (unpaid)"}
                </option>
              ))}
          </Select>
        </Field>
        <Field label="From" htmlFor="leave-from">
          <Input
            id="leave-from"
            type="date"
            value={form.starts_on}
            onChange={set("starts_on")}
          />
        </Field>
        <Field
          label="To"
          htmlFor="leave-to"
          hint={
            days
              ? `${days} day${days === 1 ? "" : "s"}`
              : "Ends on or after it starts"
          }
        >
          <Input
            id="leave-to"
            type="date"
            value={form.ends_on}
            onChange={set("ends_on")}
          />
        </Field>
        <div className="sm:col-span-2">
          <Field label="Reason" htmlFor="leave-reason">
            <Input
              id="leave-reason"
              value={form.reason}
              onChange={set("reason")}
            />
          </Field>
        </div>
      </div>
      <div className="mt-3">
        <Button
          disabled={
            !form.employee || !form.leave_type || !days || create.isPending
          }
          onClick={() => create.mutate()}
        >
          Ask for leave
        </Button>
        <ErrorNotice error={create.error} />
      </div>
    </Card>
  );
}

function LeaveTypes({ types }: { types: LeaveType[] }) {
  const client = useQueryClient();
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [paid, setPaid] = useState("true");
  const create = useMutation({
    mutationFn: () =>
      api("/leave-types/", {
        method: "POST",
        body: { code, name, paid: paid === "true" },
      }),
    onSuccess: () => {
      setCode("");
      setName("");
      client.invalidateQueries({ queryKey: ["leave-types"] });
    },
  });
  return (
    <Card title="Leave types">
      {types.length ? (
        <ul className="mb-3 space-y-1 text-sm">
          {types.map((t) => (
            <li key={t.id}>
              <span className="font-mono text-xs">{t.code}</span> {t.name} ·{" "}
              {t.paid ? "paid" : "unpaid"}
            </li>
          ))}
        </ul>
      ) : null}
      <div className="flex flex-wrap items-end gap-2">
        <Field label="Code" htmlFor="lt-code">
          <Input
            id="lt-code"
            value={code}
            onChange={(e) => setCode(e.target.value)}
          />
        </Field>
        <Field label="Name" htmlFor="lt-name">
          <Input
            id="lt-name"
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        </Field>
        <Field label="Pay" htmlFor="lt-paid">
          <Select
            id="lt-paid"
            value={paid}
            onChange={(e) => setPaid(e.target.value)}
          >
            <option value="true">Paid</option>
            <option value="false">Unpaid</option>
          </Select>
        </Field>
        <Button
          disabled={!code.trim() || !name.trim() || create.isPending}
          onClick={() => create.mutate()}
        >
          Add leave type
        </Button>
      </div>
      <ErrorNotice error={create.error} />
    </Card>
  );
}
