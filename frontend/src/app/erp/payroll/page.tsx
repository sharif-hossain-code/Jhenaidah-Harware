"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { PayrollNotice } from "@/components/erp/payroll-notice";
import { StatusBadge } from "@/components/inventory/parts";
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
import { formatPrice } from "@/lib/decimal";
import { qatarToday } from "@/lib/delivery";
import { monthLabel, type PayComponent, type PayrollRun } from "@/lib/hr";
import { canOrganizationWide, formatDateTime } from "@/lib/permissions";
import { useMe } from "@/lib/session";

export default function PayrollPage() {
  const { data: me } = useMe();
  const runs = useQuery({
    queryKey: ["payroll-runs"],
    queryFn: () => api<Paginated<PayrollRun>>("/payroll-runs/"),
  });
  const manage = canOrganizationWide(me, "payroll.manage");
  return (
    <>
      <PageHeader
        title="Payroll records"
        description="A month's pay worked out from each employee's pay terms, approved unpaid leave and sales commission. Someone other than the person who calculated it approves it."
      />
      <PayrollNotice />
      <div className="grid gap-6 lg:grid-cols-2">
        {manage ? <NewRun /> : null}
        <Components manage={manage} />
      </div>
      <div className="mt-6">
        <Card title="Months">
          {runs.isPending ? (
            <Loading />
          ) : runs.error ? (
            <ErrorNotice error={runs.error} />
          ) : runs.data.results.length === 0 ? (
            <EmptyState>No payroll records yet.</EmptyState>
          ) : (
            <Table
              head={["Month", "Employees", "Net total", "Status", "Calculated"]}
            >
              {runs.data.results.map((r) => (
                <tr key={r.id}>
                  <Td>
                    <Link
                      className="text-blue hover:underline"
                      href={`/erp/payroll/${r.id}`}
                    >
                      {monthLabel(r.year, r.month)}
                    </Link>
                    <span className="block font-mono text-xs text-muted">
                      {r.number}
                    </span>
                  </Td>
                  <Td>{r.employees}</Td>
                  <Td>{formatPrice(r.total_net)}</Td>
                  <Td>
                    <StatusBadge status={r.status} label={r.status_label} />
                  </Td>
                  <Td className="text-xs">
                    {formatDateTime(r.calculated_at)} · {r.prepared_by_name}
                  </Td>
                </tr>
              ))}
            </Table>
          )}
        </Card>
      </div>
    </>
  );
}

function NewRun() {
  const router = useRouter();
  const client = useQueryClient();
  const today = qatarToday();
  const [month, setMonth] = useState(today.slice(0, 7));
  const [basis, setBasis] = useState("30");
  const create = useMutation({
    mutationFn: () =>
      api<PayrollRun>("/payroll-runs/", {
        method: "POST",
        body: {
          year: Number(month.slice(0, 4)),
          month: Number(month.slice(5, 7)),
          days_basis: Number(basis),
        },
      }),
    onSuccess: (r) => {
      client.invalidateQueries({ queryKey: ["payroll-runs"] });
      router.push(`/erp/payroll/${r.id}`);
    },
  });
  return (
    <Card title="Work out a month">
      <div className="flex flex-wrap items-end gap-2">
        <Field label="Month" htmlFor="run-month">
          <Input
            id="run-month"
            type="month"
            value={month}
            max={today.slice(0, 7)}
            onChange={(e) => setMonth(e.target.value)}
          />
        </Field>
        <Field
          label="Days in a pay month"
          htmlFor="run-basis"
          hint="Used to price a day of unpaid leave"
        >
          <Select
            id="run-basis"
            value={basis}
            onChange={(e) => setBasis(e.target.value)}
          >
            {["28", "29", "30", "31"].map((d) => (
              <option key={d} value={d}>
                {d}
              </option>
            ))}
          </Select>
        </Field>
        <Button
          disabled={!/^\d{4}-\d{2}$/.test(month) || create.isPending}
          onClick={() => create.mutate()}
        >
          Calculate
        </Button>
      </div>
      <ErrorNotice error={create.error} />
    </Card>
  );
}

function Components({ manage }: { manage: boolean }) {
  const client = useQueryClient();
  const list = useQuery({
    queryKey: ["pay-components"],
    queryFn: () =>
      api<Paginated<PayComponent>>("/pay-components/").then((p) => p.results),
  });
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [kind, setKind] = useState("earning");
  const create = useMutation({
    mutationFn: () =>
      api("/pay-components/", { method: "POST", body: { code, name, kind } }),
    onSuccess: () => {
      setCode("");
      setName("");
      client.invalidateQueries({ queryKey: ["pay-components"] });
    },
  });
  return (
    <Card title="Allowances and deductions">
      {list.isPending ? (
        <Loading />
      ) : list.error ? (
        <ErrorNotice error={list.error} />
      ) : list.data.length === 0 ? (
        <EmptyState>
          None yet. Add housing, transport or a loan repayment, then give
          amounts on each employee.
        </EmptyState>
      ) : (
        <ul className="mb-3 space-y-1 text-sm">
          {list.data.map((c) => (
            <li key={c.id}>
              <span className="font-mono text-xs">{c.code}</span> {c.name} ·{" "}
              {c.kind_label.toLowerCase()}
              {c.is_active ? "" : " (archived)"}
            </li>
          ))}
        </ul>
      )}
      {manage ? (
        <div className="flex flex-wrap items-end gap-2">
          <Field label="Code" htmlFor="pc-code">
            <Input
              id="pc-code"
              value={code}
              onChange={(e) => setCode(e.target.value)}
            />
          </Field>
          <Field label="Name" htmlFor="pc-name">
            <Input
              id="pc-name"
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </Field>
          <Field label="Kind" htmlFor="pc-kind">
            <Select
              id="pc-kind"
              value={kind}
              onChange={(e) => setKind(e.target.value)}
            >
              <option value="earning">Earning</option>
              <option value="deduction">Deduction</option>
            </Select>
          </Field>
          <Button
            disabled={!code.trim() || !name.trim() || create.isPending}
            onClick={() => create.mutate()}
          >
            Add
          </Button>
          <ErrorNotice error={create.error} />
        </div>
      ) : null}
    </Card>
  );
}
