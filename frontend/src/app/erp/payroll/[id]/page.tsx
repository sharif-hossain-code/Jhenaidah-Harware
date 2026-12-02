"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useParams } from "next/navigation";
import { Fragment, useState } from "react";

import { PayrollNotice } from "@/components/erp/payroll-notice";
import { StatusBadge } from "@/components/inventory/parts";
import {
  Button,
  Card,
  EmptyState,
  ErrorNotice,
  Loading,
  PageHeader,
  Table,
  Td,
} from "@/components/ui";
import { api } from "@/lib/api";
import { formatPrice } from "@/lib/decimal";
import { monthLabel, type PayrollRun } from "@/lib/hr";
import { canOrganizationWide, formatDateTime } from "@/lib/permissions";
import { useMe } from "@/lib/session";

export default function PayrollRunPage() {
  const { id } = useParams<{ id: string }>();
  const { data: me } = useMe();
  const client = useQueryClient();
  const [open, setOpen] = useState<string | null>(null);
  const run = useQuery({
    queryKey: ["payroll-runs", id],
    queryFn: () => api<PayrollRun>(`/payroll-runs/${id}/`),
  });
  const step = useMutation({
    mutationFn: (name: "recalculate" | "approve") =>
      api<PayrollRun>(`/payroll-runs/${id}/${name}/`, { method: "POST" }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["payroll-runs"] }),
  });
  if (run.isPending) return <Loading />;
  if (run.error) return <ErrorNotice error={run.error} />;
  const r = run.data;
  const draft = r.status === "draft";
  return (
    <>
      <PageHeader
        title={`Payroll record, ${monthLabel(r.year, r.month)}`}
        description={`${r.number} · calculated ${formatDateTime(r.calculated_at)} by ${r.prepared_by_name}${
          r.approved_by_name ? ` · approved by ${r.approved_by_name}` : ""
        }`}
        actions={
          <div className="flex items-center gap-2">
            <span data-testid="run-status">
              <StatusBadge status={r.status} label={r.status_label} main />
            </span>
            {draft && canOrganizationWide(me, "payroll.manage") ? (
              <Button
                variant="secondary"
                disabled={step.isPending}
                onClick={() => step.mutate("recalculate")}
              >
                Calculate again
              </Button>
            ) : null}
            {draft && canOrganizationWide(me, "payroll.approve") ? (
              <Button
                disabled={step.isPending}
                onClick={() => step.mutate("approve")}
              >
                Approve
              </Button>
            ) : null}
          </div>
        }
      />
      <PayrollNotice text={r.disclaimer} />
      <ErrorNotice error={step.error} />
      <Card title={`Payslips · net total ${formatPrice(r.total_net)}`}>
        {r.payslips?.length ? (
          <Table
            head={[
              "Employee",
              "Base",
              "Allowances",
              "Commission",
              "Deductions",
              "Unpaid leave",
              "Net",
              "",
            ]}
          >
            {r.payslips.map((s) => (
              <Fragment key={s.id}>
                <tr>
                  <Td>
                    {s.employee_name}
                    <span className="block font-mono text-xs text-muted">
                      {s.employee_number}
                    </span>
                  </Td>
                  <Td>{formatPrice(s.base_pay)}</Td>
                  <Td>{formatPrice(s.earnings)}</Td>
                  <Td>{formatPrice(s.commission)}</Td>
                  <Td>{formatPrice(s.deductions)}</Td>
                  <Td>
                    {formatPrice(s.unpaid_leave)}
                    {s.unpaid_leave_days ? (
                      <span className="block text-xs text-muted">
                        {s.unpaid_leave_days} days
                      </span>
                    ) : null}
                  </Td>
                  <Td className="font-medium">
                    <span data-testid={`net-${s.employee_number}`}>
                      {formatPrice(s.net)}
                    </span>
                  </Td>
                  <Td className="text-right">
                    <Button
                      variant="ghost"
                      onClick={() => setOpen(open === s.id ? null : s.id)}
                    >
                      {open === s.id ? "Hide" : "Lines"}
                    </Button>
                  </Td>
                </tr>
                {open === s.id ? (
                  <tr>
                    <td colSpan={8} className="bg-background px-3 py-2">
                      <ul className="space-y-1 text-xs">
                        {s.lines.map((l) => (
                          <li key={l.code}>
                            {l.kind === "deduction" ? "−" : "+"} {l.name}{" "}
                            {formatPrice(l.amount)}
                            {l.detail ? (
                              <span className="text-muted"> ({l.detail})</span>
                            ) : null}
                          </li>
                        ))}
                      </ul>
                    </td>
                  </tr>
                ) : null}
              </Fragment>
            ))}
          </Table>
        ) : (
          <EmptyState>No one had pay terms for this month.</EmptyState>
        )}
        {r.skipped.length ? (
          <p className="mt-3 text-sm text-muted">
            Not included:{" "}
            {r.skipped
              .map((s) => `${s.employee} ${s.name} (${s.reason.toLowerCase()})`)
              .join(", ")}
            .
          </p>
        ) : null}
      </Card>
    </>
  );
}
