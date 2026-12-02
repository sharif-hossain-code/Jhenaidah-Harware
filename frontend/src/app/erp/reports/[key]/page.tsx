"use client";

import { useQuery } from "@tanstack/react-query";
import { useParams } from "next/navigation";
import { useState } from "react";

import {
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
import { qatarToday } from "@/lib/delivery";
import { canAnywhere } from "@/lib/permissions";
import {
  isNumeric,
  reportParams,
  type ReportFilters,
  type ReportInfo,
  type ReportResult,
} from "@/lib/reports";
import { useMe } from "@/lib/session";

export default function ReportPage() {
  const { key } = useParams<{ key: string }>();
  const { data: me } = useMe();
  const today = qatarToday();
  const [filters, setFilters] = useState<ReportFilters>({
    date_from: `${today.slice(0, 8)}01`,
    date_to: today,
    days: "90",
  });
  const branches = useBranches();
  const info = useQuery({
    queryKey: ["reports"],
    queryFn: () => api<ReportInfo[]>("/reports/"),
  });
  const allowed = info.data?.find((r) => r.key === key)?.filters ?? [];
  const params = reportParams(filters, allowed);
  const report = useQuery({
    queryKey: ["reports", key, params],
    queryFn: () => api<ReportResult>(`/reports/${key}/`, { params }),
    enabled: info.isSuccess,
  });
  const set = (k: keyof ReportFilters) => (e: { target: { value: string } }) =>
    setFilters((f) => ({ ...f, [k]: e.target.value }));
  const download = (kind: string) =>
    `/api/v1/reports/${key}/?${new URLSearchParams({ ...params, export: kind })}`;
  if (info.error) return <ErrorNotice error={info.error} />;
  if (report.error) return <ErrorNotice error={report.error} />;
  if (!report.data) return <Loading />;
  const r = report.data;
  return (
    <>
      <PageHeader
        title={r.title}
        description={
          allowed.includes("date_from")
            ? `${r.date_from} to ${r.date_to}`
            : `As at ${r.date_to}`
        }
        actions={
          canAnywhere(me, "reports.export") ? (
            <div className="flex gap-3 text-sm">
              {["csv", "xlsx", "pdf"].map((kind) => (
                <a
                  key={kind}
                  className="text-blue hover:underline"
                  href={download(kind)}
                >
                  {kind.toUpperCase()}
                </a>
              ))}
            </div>
          ) : null
        }
      />
      <div className="mb-4 flex flex-wrap items-end gap-3">
        {allowed.includes("date_from") ? (
          <Field label="From" htmlFor="rep-from">
            <Input
              id="rep-from"
              type="date"
              value={filters.date_from}
              onChange={set("date_from")}
            />
          </Field>
        ) : null}
        {allowed.includes("date_to") ? (
          <Field
            label={allowed.includes("date_from") ? "To" : "As at"}
            htmlFor="rep-to"
          >
            <Input
              id="rep-to"
              type="date"
              value={filters.date_to}
              onChange={set("date_to")}
            />
          </Field>
        ) : null}
        {allowed.includes("branch") ? (
          <Field label="Branch" htmlFor="rep-branch">
            <Select
              id="rep-branch"
              value={filters.branch ?? ""}
              onChange={set("branch")}
            >
              <option value="">All I can see</option>
              {(branches.data ?? []).map((b) => (
                <option key={b.id} value={b.id}>
                  {b.code} · {b.name}
                </option>
              ))}
            </Select>
          </Field>
        ) : null}
        {allowed.includes("channel") ? (
          <Field label="Channel" htmlFor="rep-channel">
            <Select
              id="rep-channel"
              value={filters.channel ?? ""}
              onChange={set("channel")}
            >
              <option value="">All</option>
              <option value="till">Till</option>
              <option value="online">Online store</option>
              <option value="trade">Trade invoices</option>
            </Select>
          </Field>
        ) : null}
        {allowed.includes("days") ? (
          <Field label="Not sold for (days)" htmlFor="rep-days">
            <Input
              id="rep-days"
              inputMode="numeric"
              value={filters.days}
              onChange={set("days")}
            />
          </Field>
        ) : null}
      </div>
      <Card>
        {r.rows.length === 0 ? (
          <EmptyState>No rows for these filters.</EmptyState>
        ) : (
          <Table head={r.columns.map((c) => c.label)}>
            {r.rows.map((row, i) => (
              <tr key={i}>
                {r.columns.map((c) => (
                  <Td
                    key={c.key}
                    className={
                      isNumeric(row[c.key]) ? "text-right tabular-nums" : ""
                    }
                  >
                    {String(row[c.key] ?? "")}
                  </Td>
                ))}
              </tr>
            ))}
            <tr className="font-semibold" data-testid="report-totals">
              {r.columns.map((c, i) => (
                <Td
                  key={c.key}
                  className={
                    isNumeric(r.totals[c.key]) ? "text-right tabular-nums" : ""
                  }
                >
                  {i === 0 ? "Total" : String(r.totals[c.key] ?? "")}
                </Td>
              ))}
            </tr>
          </Table>
        )}
      </Card>
    </>
  );
}
