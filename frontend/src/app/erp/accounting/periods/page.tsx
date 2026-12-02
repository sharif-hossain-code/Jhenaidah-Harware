"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { AccountingNav } from "@/components/accounting/nav";
import { Badge, Button, Card, EmptyState, ErrorNotice, Field, Input, Loading, PageHeader, Table, Td } from "@/components/ui";
import { periodTone, type FiscalYear, type Period } from "@/lib/accounting";
import { api } from "@/lib/api";
import { canOrganizationWide } from "@/lib/permissions";
import { useMe } from "@/lib/session";

export default function PeriodsPage() {
  const { data: me } = useMe();
  const client = useQueryClient();
  const [start, setStart] = useState("");
  const years = useQuery({ queryKey: ["/accounting/fiscal-years/"], queryFn: () => api<FiscalYear[]>("/accounting/fiscal-years/") });
  const periods = useQuery({ queryKey: ["/accounting/periods/"], queryFn: () => api<Period[]>("/accounting/periods/") });
  const refresh = () => {
    void client.invalidateQueries({ queryKey: ["/accounting/periods/"] });
    void client.invalidateQueries({ queryKey: ["/accounting/fiscal-years/"] });
  };
  const create = useMutation({
    mutationFn: () => api("/accounting/fiscal-years/", { method: "POST", body: { start_date: start } }),
    onSuccess: () => {
      setStart("");
      refresh();
    },
  });
  const change = useMutation({
    mutationFn: ({ id, verb }: { id: string; verb: "close" | "reopen" | "lock" }) =>
      api<Period>(`/accounting/periods/${id}/${verb}/`, { method: "POST" }),
    onSuccess: refresh,
  });
  const mayLock = canOrganizationWide(me, "accounting.lock_period");
  return (
    <>
      <PageHeader
        title="Fiscal years and periods"
        description="Open periods take postings. Closed periods accept postings only from people who may close periods. Locked periods are final."
      />
      <AccountingNav />
      <div className="space-y-6">
        {canOrganizationWide(me, "accounting.manage") ? (
          <Card title="New fiscal year">
            <form
              className="flex flex-wrap items-end gap-3"
              onSubmit={(e) => {
                e.preventDefault();
                create.mutate();
              }}
            >
              <Field label="First day" htmlFor="fy-start" hint="Twelve monthly periods from the first of a month">
                <Input id="fy-start" type="date" value={start} onChange={(e) => setStart(e.target.value)} required />
              </Field>
              <Button type="submit" disabled={create.isPending}>
                Create
              </Button>
            </form>
            {create.error ? <ErrorNotice error={create.error} /> : null}
          </Card>
        ) : null}
        <Card title={years.data?.length ? years.data.map((y) => y.name).join(", ") : "Periods"}>
          {change.error ? <ErrorNotice error={change.error} /> : null}
          {!periods.data ? (
            <Loading />
          ) : periods.data.length === 0 ? (
            <EmptyState>No fiscal year yet.</EmptyState>
          ) : (
            <Table head={["Period", "Dates", "Status", "Journals", "Still to post", ""]}>
              {periods.data.map((p) => (
                <tr key={p.id} data-testid={`period-${p.start_date}`}>
                  <Td>
                    {p.name} <span className="text-xs text-muted">{p.fiscal_year_name}</span>
                  </Td>
                  <Td className="whitespace-nowrap text-xs">
                    {p.start_date} to {p.end_date}
                  </Td>
                  <Td>
                    <Badge tone={periodTone(p.status)}>{p.status}</Badge>
                  </Td>
                  <Td>{p.journal_count ?? 0}</Td>
                  <Td className="text-xs">
                    {p.unposted_events || p.draft_journals ? `${p.unposted_events} event(s), ${p.draft_journals} draft(s)` : "—"}
                  </Td>
                  <Td>
                    {mayLock ? (
                      <span className="flex gap-2">
                        {p.status === "open" ? (
                          <Button variant="secondary" disabled={change.isPending} onClick={() => change.mutate({ id: p.id, verb: "close" })}>
                            Close
                          </Button>
                        ) : null}
                        {p.status === "closed" ? (
                          <>
                            <Button variant="secondary" disabled={change.isPending} onClick={() => change.mutate({ id: p.id, verb: "reopen" })}>
                              Reopen
                            </Button>
                            <Button variant="secondary" disabled={change.isPending} onClick={() => change.mutate({ id: p.id, verb: "lock" })}>
                              Lock
                            </Button>
                          </>
                        ) : null}
                      </span>
                    ) : null}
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
