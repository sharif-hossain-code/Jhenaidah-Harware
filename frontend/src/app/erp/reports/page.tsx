"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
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
} from "@/components/ui";
import { api } from "@/lib/api";
import { useBranches } from "@/lib/catalog";
import { formatPrice } from "@/lib/decimal";
import { qatarToday } from "@/lib/delivery";
import { canAnywhere, canOrganizationWide } from "@/lib/permissions";
import {
  DASHBOARDS,
  tileText,
  type Dashboard,
  type ReportInfo,
} from "@/lib/reports";
import { useMe } from "@/lib/session";

export default function ReportsPage() {
  const { data: me } = useMe();
  const today = qatarToday();
  const [from, setFrom] = useState(`${today.slice(0, 8)}01`);
  const [to, setTo] = useState(today);
  const [branch, setBranch] = useState("");
  const branches = useBranches();
  const allowed = DASHBOARDS.filter((d) =>
    d.needs.every((c) =>
      d.organizationWide ? canOrganizationWide(me, c) : canAnywhere(me, c),
    ),
  );
  const [tab, setTab] = useState("");
  const current = tab || allowed[0]?.key || "";
  const list = useQuery({
    queryKey: ["reports"],
    queryFn: () => api<ReportInfo[]>("/reports/"),
  });
  const params: Record<string, string> = { date_from: from, date_to: to };
  if (branch) params.branch = branch;
  const dash = useQuery({
    queryKey: ["dashboards", current, params],
    queryFn: () => api<Dashboard>(`/dashboards/${current}/`, { params }),
    enabled: current !== "",
  });
  return (
    <>
      <PageHeader
        title="Reports and dashboards"
        description="Every figure is worked out on the server from the sales, stock, purchasing and ledger records. Definitions are in the KPI document."
      />
      <div className="mb-4 flex flex-wrap items-end gap-3">
        <Field label="From" htmlFor="dash-from">
          <Input
            id="dash-from"
            type="date"
            value={from}
            onChange={(e) => setFrom(e.target.value)}
          />
        </Field>
        <Field label="To" htmlFor="dash-to">
          <Input
            id="dash-to"
            type="date"
            value={to}
            onChange={(e) => setTo(e.target.value)}
          />
        </Field>
        <Field label="Branch" htmlFor="dash-branch">
          <Select
            id="dash-branch"
            value={branch}
            onChange={(e) => setBranch(e.target.value)}
          >
            <option value="">All I can see</option>
            {(branches.data ?? []).map((b) => (
              <option key={b.id} value={b.id}>
                {b.code} · {b.name}
              </option>
            ))}
          </Select>
        </Field>
      </div>
      {allowed.length ? (
        <div
          role="tablist"
          aria-label="Dashboards"
          className="mb-4 flex flex-wrap gap-2"
        >
          {allowed.map((d) => (
            <button
              key={d.key}
              role="tab"
              aria-selected={current === d.key}
              className={`rounded-md px-3 py-1.5 text-sm ${current === d.key ? "bg-navy text-white" : "bg-surface border border-border"}`}
              onClick={() => setTab(d.key)}
            >
              {d.label}
            </button>
          ))}
        </div>
      ) : null}
      {current === "" ? null : dash.isPending ? (
        <Loading />
      ) : dash.error ? (
        <ErrorNotice error={dash.error} />
      ) : (
        <DashboardView data={dash.data} />
      )}
      <div className="mt-6">
        <Card title="Reports">
          {list.isPending ? (
            <Loading />
          ) : list.error ? (
            <ErrorNotice error={list.error} />
          ) : list.data.length === 0 ? (
            <EmptyState>No reports for your role.</EmptyState>
          ) : (
            <ul className="grid gap-2 sm:grid-cols-2">
              {list.data.map((r) => (
                <li key={r.key}>
                  <Link
                    className="text-blue hover:underline"
                    href={`/erp/reports/${r.key}`}
                  >
                    {r.title}
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </>
  );
}

function DashboardView({ data }: { data: Dashboard }) {
  const max = Math.max(1, ...data.series.map((s) => Number(s.value)));
  return (
    <div className="space-y-4" data-testid={`dashboard-${data.key}`}>
      <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-5">
        {data.tiles.map((t) => (
          <div
            key={t.key}
            className="rounded-lg border border-border bg-surface p-3"
          >
            <p className="text-xs text-muted">{t.label}</p>
            <p
              className="mt-1 text-xl font-semibold tabular-nums"
              data-testid={`tile-${t.key}`}
            >
              {tileText(t)}
            </p>
            {t.report ? (
              <Link
                className="text-xs text-blue hover:underline"
                href={`/erp/reports/${t.report}`}
              >
                See the report
              </Link>
            ) : null}
          </div>
        ))}
      </div>
      {data.series.length ? (
        <Card title="Net sales by day">
          <ol className="space-y-1" aria-label="Net sales by day">
            {data.series.map((s) => (
              <li key={s.label} className="flex items-center gap-2 text-xs">
                <span className="w-24 shrink-0 text-muted">{s.label}</span>
                <span
                  className="h-3 rounded-sm bg-blue"
                  style={{
                    width: `${Math.max(0, (Number(s.value) / max) * 100)}%`,
                  }}
                  aria-hidden
                />
                <span className="tabular-nums">{formatPrice(s.value)}</span>
              </li>
            ))}
          </ol>
        </Card>
      ) : null}
      <div className="grid gap-4 lg:grid-cols-2">
        {data.breakdowns.map((b) => (
          <Card key={b.title} title={b.title}>
            {b.rows.length ? (
              <ul className="space-y-1 text-sm">
                {b.rows.map((r) => (
                  <li key={r.label} className="flex justify-between gap-3">
                    <span>{r.label}</span>
                    <span className="tabular-nums">{formatPrice(r.value)}</span>
                  </li>
                ))}
              </ul>
            ) : (
              <EmptyState>Nothing in this period.</EmptyState>
            )}
          </Card>
        ))}
      </div>
    </div>
  );
}
