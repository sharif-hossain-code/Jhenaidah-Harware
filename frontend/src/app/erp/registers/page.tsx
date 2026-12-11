"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import { Pager, usePageInRange } from "@/components/erp/pager";
import { StatusBadge } from "@/components/inventory/parts";
import { Badge, Button, Card, EmptyState, ErrorNotice, Field, Input, Loading, PageHeader, Select, Table, Td } from "@/components/ui";
import { api, type Paginated } from "@/lib/api";
import { useBranches } from "@/lib/catalog";
import { useWarehouses } from "@/lib/inventory";
import { canAnywhere, canInBranch, formatDateTime } from "@/lib/permissions";
import type { Register, RegisterSession } from "@/lib/pos";
import { useMe } from "@/lib/session";
import { useUrlPage, useUrlState } from "@/lib/url-state";

export default function RegistersPage() {
  const { data: me } = useMe();
  return (
    <>
      <PageHeader title="Registers" description="Tills, the warehouse each one sells from, and their sessions with cash reconciliation." />
      <div className="space-y-6">
        {canAnywhere(me, "pos.open_register") || canAnywhere(me, "pos.manage") ? <RegisterList /> : null}
        <SessionList />
      </div>
    </>
  );
}

function RegisterList() {
  const { data: me } = useMe();
  const client = useQueryClient();
  const registers = useQuery({ queryKey: ["registers", "all"], queryFn: () => api<Paginated<Register>>("/registers/").then((p) => p.results) });
  const branches = useBranches();
  const warehouses = useWarehouses();
  const [form, setForm] = useState({ code: "", name: "", branch: "", warehouse: "" });
  const create = useMutation({
    mutationFn: () => api<Register>("/registers/", { method: "POST", body: form }),
    onSuccess: () => {
      setForm({ code: "", name: "", branch: "", warehouse: "" });
      client.invalidateQueries({ queryKey: ["registers"] });
    },
  });
  const toggle = useMutation({
    mutationFn: (r: Register) => api<Register>(`/registers/${r.id}/`, { method: "PATCH", body: { is_active: !r.is_active } }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["registers"] }),
  });
  const manageable = (branches.data ?? []).filter((b) => canInBranch(me, "pos.manage", b.id));
  return (
    <Card title="Tills">
      {registers.isPending ? (
        <Loading />
      ) : registers.error ? (
        <ErrorNotice error={registers.error} />
      ) : registers.data.length === 0 ? (
        <EmptyState>No registers yet.</EmptyState>
      ) : (
        <Table head={["Code", "Name", "Branch", "Sells from", "In use", ""]}>
          {registers.data.map((r) => (
            <tr key={r.id}>
              <Td className="font-mono text-xs">{r.code}</Td>
              <Td>
                {r.name} {!r.is_active ? <Badge>Archived</Badge> : null}
              </Td>
              <Td>{r.branch_code}</Td>
              <Td>{r.warehouse_code}</Td>
              <Td className="text-xs">{r.open_session ? `${r.open_session.opened_by} since ${formatDateTime(r.open_session.opened_at)}` : "—"}</Td>
              <Td className="text-right">
                {canInBranch(me, "pos.manage", r.branch) ? (
                  <Button variant="ghost" onClick={() => toggle.mutate(r)}>
                    {r.is_active ? "Archive" : "Restore"}
                  </Button>
                ) : null}
              </Td>
            </tr>
          ))}
        </Table>
      )}
      <ErrorNotice error={toggle.error} />
      {manageable.length ? (
        <form
          className="mt-4 grid gap-3 rounded-md border border-dashed border-border p-3 sm:grid-cols-5 sm:items-end"
          onSubmit={(e) => {
            e.preventDefault();
            create.mutate();
          }}
        >
          <Field label="Code" htmlFor="reg-code">
            <Input id="reg-code" value={form.code} onChange={(e) => setForm({ ...form, code: e.target.value })} />
          </Field>
          <Field label="Name" htmlFor="reg-name">
            <Input id="reg-name" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
          </Field>
          <Field label="Branch" htmlFor="reg-branch">
            <Select id="reg-branch" value={form.branch} onChange={(e) => setForm({ ...form, branch: e.target.value, warehouse: "" })}>
              <option value="">Choose…</option>
              {manageable.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.code} · {b.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Sells from" htmlFor="reg-warehouse">
            <Select id="reg-warehouse" value={form.warehouse} onChange={(e) => setForm({ ...form, warehouse: e.target.value })}>
              <option value="">Choose…</option>
              {(warehouses.data ?? [])
                .filter((w) => w.branch === form.branch)
                .map((w) => (
                  <option key={w.id} value={w.id}>
                    {w.code} · {w.name}
                  </option>
                ))}
            </Select>
          </Field>
          <Button type="submit" disabled={!form.code.trim() || !form.name.trim() || !form.branch || !form.warehouse || create.isPending}>
            Add register
          </Button>
          <div className="sm:col-span-5">
            <ErrorNotice error={create.error} />
          </div>
        </form>
      ) : null}
    </Card>
  );
}

function SessionList() {
  const [status, setStatus] = useUrlState("status");
  const [page, setPage] = useUrlPage();
  const params: Record<string, string> = { page: String(page) };
  if (status) params.status = status;
  const sessions = useQuery({ placeholderData: keepPreviousData, queryKey: ["register-sessions", params], queryFn: () => api<Paginated<RegisterSession>>("/register-sessions/", { params }) });
  usePageInRange(sessions, page, setPage);
  return (
    <Card
      title="Sessions"
      actions={
        <div className="w-40">
          <label className="sr-only" htmlFor="session-status">
            Status
          </label>
          <Select id="session-status" value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}>
            <option value="">All sessions</option>
            <option value="open">Open</option>
            <option value="closed">Closed</option>
          </Select>
        </div>
      }
    >
      {sessions.isPending ? (
        <Loading />
      ) : sessions.error ? (
        <ErrorNotice error={sessions.error} />
      ) : sessions.data.results.length === 0 ? (
        <EmptyState>No sessions yet.</EmptyState>
      ) : (
        <>
          <Table stale={sessions.isPlaceholderData} head={["Session", "Status", "Register", "Cashier", "Opened", "Closed", "Expected", "Counted", "Difference"]}>
            {sessions.data.results.map((s) => (
              <tr key={s.id}>
                <Td className="font-mono text-xs">
                  <Link className="text-blue hover:underline" href={`/erp/registers/sessions/${s.id}`}>
                    {s.number}
                  </Link>
                </Td>
                <Td>
                  <StatusBadge status={s.status} label={s.status_label} />
                </Td>
                <Td>
                  {s.branch_code} · {s.register_code}
                </Td>
                <Td>{s.opened_by}</Td>
                <Td className="whitespace-nowrap text-xs">{formatDateTime(s.opened_at)}</Td>
                <Td className="whitespace-nowrap text-xs">{formatDateTime(s.closed_at)}</Td>
                <Td>{s.expected_cash ?? "—"}</Td>
                <Td>{s.counted_cash ?? "—"}</Td>
                <Td>{s.difference === null ? "—" : <Badge tone={s.difference === "0.00" ? "success" : "danger"}>{s.difference}</Badge>}</Td>
              </tr>
            ))}
          </Table>
          <Pager page={page} count={sessions.data.count} onChange={setPage} />
        </>
      )}
    </Card>
  );
}
