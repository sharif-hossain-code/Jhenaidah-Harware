"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useParams } from "next/navigation";

import { SessionReportView } from "@/components/pos/session-report";
import { Button, ErrorNotice, Loading, PageHeader } from "@/components/ui";
import { api } from "@/lib/api";
import type { SessionReport } from "@/lib/pos";

export default function PosSessionReportPage() {
  const { id } = useParams<{ id: string }>();
  const report = useQuery({ queryKey: ["register-sessions", id, "report"], queryFn: () => api<SessionReport>(`/register-sessions/${id}/report/`) });
  if (report.isPending) return <Loading />;
  if (report.error) return <ErrorNotice error={report.error} />;
  return (
    <>
      <PageHeader
        title="Cash reconciliation"
        description="Expected cash is worked out from the session's sales, refunds and cash movements."
        actions={
          <div className="flex gap-2 print:hidden">
            <Button onClick={() => window.print()}>Print</Button>
            <Link href="/pos" className="rounded-md border border-border bg-surface px-3.5 py-2 text-sm font-medium hover:bg-background">
              Back to till
            </Link>
          </div>
        }
      />
      <SessionReportView report={report.data} />
    </>
  );
}
