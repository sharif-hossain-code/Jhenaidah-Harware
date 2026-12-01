"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useParams } from "next/navigation";
import { useState } from "react";

import { BackLink } from "@/components/inventory/parts";
import { SessionReportView } from "@/components/pos/session-report";
import { Button, Card, ErrorNotice, Field, Input, Loading, PageHeader } from "@/components/ui";
import { api } from "@/lib/api";
import { isMoney } from "@/lib/money";
import { canInBranch } from "@/lib/permissions";
import type { SessionReport } from "@/lib/pos";
import { useMe } from "@/lib/session";

export default function SessionPage() {
  const { id } = useParams<{ id: string }>();
  const { data: me } = useMe();
  const client = useQueryClient();
  const key = ["register-sessions", id, "report"];
  const report = useQuery({ queryKey: key, queryFn: () => api<SessionReport>(`/register-sessions/${id}/report/`) });
  const [counted, setCounted] = useState("");
  const close = useMutation({
    mutationFn: () => api<SessionReport>(`/register-sessions/${id}/close/`, { method: "POST", body: { counted_cash: counted.trim(), note: "Closed by a manager" } }),
    onSuccess: (r) => client.setQueryData(key, r),
  });
  if (report.isPending) return <Loading />;
  if (report.error) return <ErrorNotice error={report.error} />;
  const s = report.data.session;
  return (
    <>
      <BackLink href="/erp/registers">Registers</BackLink>
      <PageHeader title={`Cash reconciliation ${s.number}`} actions={<Button variant="secondary" onClick={() => window.print()}>Print</Button>} />
      <SessionReportView report={report.data} />
      {s.status === "open" && canInBranch(me, "pos.manage", s.branch) ? (
        <div className="mt-4">
          <Card title="Close this session">
            <form
              className="flex flex-wrap items-end gap-3"
              onSubmit={(e) => {
                e.preventDefault();
                close.mutate();
              }}
            >
              <Field label="Counted cash" htmlFor="mgr-counted">
                <Input id="mgr-counted" inputMode="decimal" value={counted} onChange={(e) => setCounted(e.target.value)} />
              </Field>
              <Button type="submit" variant="danger" disabled={!isMoney(counted) || close.isPending}>
                Close session
              </Button>
            </form>
            <ErrorNotice error={close.error} />
          </Card>
        </div>
      ) : null}
    </>
  );
}
