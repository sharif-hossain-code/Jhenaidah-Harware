"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useParams } from "next/navigation";
import { useState } from "react";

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
import { api } from "@/lib/api";
import { useBranches } from "@/lib/catalog";
import { formatPrice, isDecimal } from "@/lib/decimal";
import { qatarToday } from "@/lib/delivery";
import type {
  BranchLink,
  Compensation,
  Employee,
  PayComponent,
} from "@/lib/hr";
import { canOrganizationWide } from "@/lib/permissions";
import { useMe } from "@/lib/session";

export default function EmployeePage() {
  const { id } = useParams<{ id: string }>();
  const { data: me } = useMe();
  const employee = useQuery({
    queryKey: ["employees", id],
    queryFn: () => api<Employee>(`/employees/${id}/`),
  });
  if (employee.isPending) return <Loading />;
  if (employee.error) return <ErrorNotice error={employee.error} />;
  const e = employee.data;
  const manage = canOrganizationWide(me, "employees.manage");
  return (
    <>
      <PageHeader
        title={`${e.number} ${e.full_name}`}
        description={`${e.job_title}${e.department_name ? ` · ${e.department_name}` : ""}`}
        actions={
          <span data-testid="employee-status">
            <Badge tone={e.status === "active" ? "success" : "neutral"}>
              {e.status_label}
            </Badge>
          </span>
        }
      />
      <div className="grid gap-6 lg:grid-cols-2">
        <Details employee={e} manage={manage} />
        <Branches employee={e} manage={manage} />
        {canOrganizationWide(me, "payroll.view") ? (
          <Pay
            employee={e}
            manage={canOrganizationWide(me, "payroll.manage")}
          />
        ) : null}
      </div>
    </>
  );
}

function Row({
  label,
  value,
}: {
  label: string;
  value: string | null | undefined;
}) {
  return (
    <div className="flex justify-between gap-3 border-b border-border py-1.5 text-sm last:border-0">
      <span className="text-muted">{label}</span>
      <span className="text-right">{value || "—"}</span>
    </div>
  );
}

function Details({
  employee: e,
  manage,
}: {
  employee: Employee;
  manage: boolean;
}) {
  const client = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [form, setForm] = useState({
    job_title: e.job_title,
    phone: e.phone,
    email: e.email,
    national_id: e.national_id ?? "",
    nationality: e.nationality ?? "",
    bank_iban: e.bank_iban ?? "",
    emergency_contact: e.emergency_contact ?? "",
  });
  const save = useMutation({
    mutationFn: () =>
      api<Employee>(`/employees/${e.id}/`, { method: "PATCH", body: form }),
    onSuccess: () => {
      setEditing(false);
      client.invalidateQueries({ queryKey: ["employees"] });
    },
  });
  const personal = e.national_id !== undefined;
  const set = (k: keyof typeof form) => (ev: { target: { value: string } }) =>
    setForm((f) => ({ ...f, [k]: ev.target.value }));
  return (
    <Card
      title="Details"
      actions={
        manage && !editing ? (
          <Button variant="ghost" onClick={() => setEditing(true)}>
            Edit
          </Button>
        ) : null
      }
    >
      {editing ? (
        <div className="grid gap-3 sm:grid-cols-2">
          {(
            [
              ["job_title", "Job title"],
              ["phone", "Phone"],
              ["email", "Email"],
              ["national_id", "ID number"],
              ["nationality", "Nationality"],
              ["bank_iban", "Bank account (IBAN)"],
              ["emergency_contact", "Emergency contact"],
            ] as const
          ).map(([k, label]) => (
            <Field key={k} label={label} htmlFor={`emp-${k}`}>
              <Input id={`emp-${k}`} value={form[k]} onChange={set(k)} />
            </Field>
          ))}
          <div className="flex gap-2 sm:col-span-2">
            <Button
              disabled={save.isPending || !form.job_title.trim()}
              onClick={() => save.mutate()}
            >
              Save details
            </Button>
            <Button variant="secondary" onClick={() => setEditing(false)}>
              Back
            </Button>
          </div>
          <ErrorNotice error={save.error} />
        </div>
      ) : (
        <div>
          <Row label="Hired" value={e.hire_date} />
          {e.end_date ? <Row label="Last day" value={e.end_date} /> : null}
          <Row label="Phone" value={e.phone} />
          <Row label="Email" value={e.email} />
          <Row label="Login" value={e.username} />
          {personal ? (
            <>
              <Row label="ID number" value={e.national_id} />
              <Row label="Nationality" value={e.nationality} />
              <Row label="Bank account (IBAN)" value={e.bank_iban} />
              <Row label="Emergency contact" value={e.emergency_contact} />
            </>
          ) : null}
        </div>
      )}
    </Card>
  );
}

function Branches({
  employee: e,
  manage,
}: {
  employee: Employee;
  manage: boolean;
}) {
  const client = useQueryClient();
  const branches = useBranches(manage);
  const [branch, setBranch] = useState("");
  const [primary, setPrimary] = useState("true");
  const [startsOn, setStartsOn] = useState(qatarToday());
  const [lastDay, setLastDay] = useState(qatarToday());
  const history = useQuery({
    queryKey: ["employees", e.id, "assignments"],
    queryFn: () => api<BranchLink[]>(`/employees/${e.id}/assignments/`),
  });
  const refresh = () => client.invalidateQueries({ queryKey: ["employees"] });
  const assign = useMutation({
    mutationFn: () =>
      api(`/employees/${e.id}/assign/`, {
        method: "POST",
        body: { branch, starts_on: startsOn, primary: primary === "true" },
      }),
    onSuccess: refresh,
  });
  const left = useMutation({
    mutationFn: () =>
      api(`/employees/${e.id}/left/`, {
        method: "POST",
        body: { end_date: lastDay },
      }),
    onSuccess: refresh,
  });
  return (
    <Card title="Branches">
      {history.isPending ? (
        <Loading />
      ) : history.error ? (
        <ErrorNotice error={history.error} />
      ) : (
        <Table head={["Branch", "Role", "From", "Until"]}>
          {history.data.map((a) => (
            <tr key={a.id}>
              <Td>
                {a.branch_code} · {a.branch_name}
              </Td>
              <Td className="text-xs">
                {a.primary ? "Main branch" : "Also works here"}
              </Td>
              <Td className="text-xs">{a.starts_on}</Td>
              <Td className="text-xs">{a.ends_on ?? "Now"}</Td>
            </tr>
          ))}
        </Table>
      )}
      {manage && e.status === "active" ? (
        <div className="mt-4 space-y-4">
          <div className="flex flex-wrap items-end gap-2">
            <Field label="Branch" htmlFor="assign-branch">
              <Select
                id="assign-branch"
                value={branch}
                onChange={(ev) => setBranch(ev.target.value)}
              >
                <option value="">Choose</option>
                {(branches.data ?? []).map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.code} · {b.name}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="As" htmlFor="assign-primary">
              <Select
                id="assign-primary"
                value={primary}
                onChange={(ev) => setPrimary(ev.target.value)}
              >
                <option value="true">Main branch (moves them)</option>
                <option value="false">Also works here</option>
              </Select>
            </Field>
            <Field label="From" htmlFor="assign-from">
              <Input
                id="assign-from"
                type="date"
                value={startsOn}
                onChange={(ev) => setStartsOn(ev.target.value)}
              />
            </Field>
            <Button
              disabled={!branch || assign.isPending}
              onClick={() => assign.mutate()}
            >
              Assign branch
            </Button>
          </div>
          <ErrorNotice error={assign.error} />
          <div className="flex flex-wrap items-end gap-2">
            <Field label="Last working day" htmlFor="emp-last-day">
              <Input
                id="emp-last-day"
                type="date"
                value={lastDay}
                onChange={(ev) => setLastDay(ev.target.value)}
              />
            </Field>
            <Button
              variant="secondary"
              disabled={!lastDay || left.isPending}
              onClick={() => left.mutate()}
            >
              Record leaving
            </Button>
          </div>
          <ErrorNotice error={left.error} />
        </div>
      ) : null}
    </Card>
  );
}

function Pay({ employee: e, manage }: { employee: Employee; manage: boolean }) {
  const client = useQueryClient();
  const pay = useQuery({
    queryKey: ["employees", e.id, "pay"],
    queryFn: () => api<Compensation[]>(`/employees/${e.id}/pay/`),
  });
  const components = useQuery({
    queryKey: ["pay-components"],
    queryFn: () =>
      api<{ results: PayComponent[] }>("/pay-components/").then(
        (p) => p.results,
      ),
    enabled: manage,
  });
  const [startsOn, setStartsOn] = useState(qatarToday());
  const [base, setBase] = useState("");
  const [rate, setRate] = useState("0");
  const [amounts, setAmounts] = useState<Record<string, string>>({});
  const lines = Object.entries(amounts)
    .filter(([, v]) => v.trim() !== "")
    .map(([component, amount]) => ({ component, amount: amount.trim() }));
  const valid =
    isDecimal(base, 2) &&
    isDecimal(rate, 2) &&
    lines.every((l) => isDecimal(l.amount, 2) && Number(l.amount) > 0);
  const save = useMutation({
    mutationFn: () =>
      api(`/employees/${e.id}/set-pay/`, {
        method: "POST",
        body: {
          starts_on: startsOn,
          base_salary: base,
          commission_rate: rate,
          lines,
        },
      }),
    onSuccess: () => {
      setBase("");
      setAmounts({});
      client.invalidateQueries({ queryKey: ["employees", e.id, "pay"] });
    },
  });
  return (
    <Card title="Pay terms">
      <p className="mb-3 text-xs text-muted">
        Pay terms are never edited: a change starts from a date and keeps the
        history. Payroll here is a record, not statutory payroll.
      </p>
      {pay.isPending ? (
        <Loading />
      ) : pay.error ? (
        <ErrorNotice error={pay.error} />
      ) : pay.data.length === 0 ? (
        <EmptyState>No pay terms yet.</EmptyState>
      ) : (
        <Table
          head={["From", "Base", "Commission", "Allowances and deductions"]}
        >
          {pay.data.map((c) => (
            <tr key={c.id}>
              <Td className="text-xs">{c.starts_on}</Td>
              <Td>{formatPrice(c.base_salary)}</Td>
              <Td className="text-xs">{c.commission_rate} %</Td>
              <Td className="text-xs">
                {c.lines.length
                  ? c.lines
                      .map(
                        (l) =>
                          `${l.kind === "deduction" ? "−" : "+"}${l.name} ${formatPrice(l.amount)}`,
                      )
                      .join(", ")
                  : "—"}
              </Td>
            </tr>
          ))}
        </Table>
      )}
      {manage ? (
        <div className="mt-4 grid gap-3 sm:grid-cols-3">
          <Field label="From" htmlFor="pay-from">
            <Input
              id="pay-from"
              type="date"
              value={startsOn}
              onChange={(ev) => setStartsOn(ev.target.value)}
            />
          </Field>
          <Field label="Monthly base salary" htmlFor="pay-base">
            <Input
              id="pay-base"
              inputMode="decimal"
              value={base}
              onChange={(ev) => setBase(ev.target.value)}
            />
          </Field>
          <Field label="Commission on sales (%)" htmlFor="pay-rate">
            <Input
              id="pay-rate"
              inputMode="decimal"
              value={rate}
              onChange={(ev) => setRate(ev.target.value)}
            />
          </Field>
          {(components.data ?? [])
            .filter((c) => c.is_active)
            .map((c) => (
              <Field
                key={c.id}
                label={`${c.name} (${c.kind_label.toLowerCase()})`}
                htmlFor={`pay-${c.code}`}
              >
                <Input
                  id={`pay-${c.code}`}
                  inputMode="decimal"
                  value={amounts[c.id] ?? ""}
                  onChange={(ev) =>
                    setAmounts((a) => ({ ...a, [c.id]: ev.target.value }))
                  }
                />
              </Field>
            ))}
          <div className="sm:col-span-3">
            <Button
              disabled={!valid || save.isPending}
              onClick={() => save.mutate()}
            >
              Save pay terms
            </Button>
            <ErrorNotice error={save.error} />
          </div>
        </div>
      ) : null}
    </Card>
  );
}
