"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";

import { AccountingNav, Amount } from "@/components/accounting/nav";
import { Badge, Button, Card, ErrorNotice, Loading, PageHeader } from "@/components/ui";
import { periodTone, type Period } from "@/lib/accounting";
import { api } from "@/lib/api";
import { canOrganizationWide } from "@/lib/permissions";
import { useMe } from "@/lib/session";

type Overview = {
  today: string;
  current_period: Period | null;
  earlier_periods_open: number;
  events: Record<"pending" | "posted" | "failed" | "skipped", number>;
  draft_journals: number;
  has_chart: boolean;
  month: { revenue: string; gross_profit: string; net_profit: string };
};

export default function AccountingOverviewPage() {
  const { data: me } = useMe();
  const client = useQueryClient();
  const overview = useQuery({ queryKey: ["accounting-overview"], queryFn: () => api<Overview>("/accounting/overview/") });
  const post = useMutation({
    mutationFn: () => api<Record<string, number>>("/accounting/events/post-pending/", { method: "POST" }),
    onSuccess: () => void client.invalidateQueries({ queryKey: ["accounting-overview"] }),
  });
  if (!canOrganizationWide(me, "accounting.view")) return <p className="text-sm text-muted">Accounting is not available to you.</p>;
  const o = overview.data;
  return (
    <>
      <PageHeader title="Accounting" description="Double-entry books posted from sales, payments, stock, purchasing and deliveries." />
      <AccountingNav />
      {overview.error ? <ErrorNotice error={overview.error} /> : null}
      {!o ? (
        <Loading />
      ) : (
        <div className="grid gap-6 lg:grid-cols-3">
          <Card title="This period">
            {o.current_period ? (
              <p className="text-sm">
                <span className="font-medium">{o.current_period.name}</span>{" "}
                <Badge tone={periodTone(o.current_period.status)}>{o.current_period.status}</Badge>
              </p>
            ) : (
              <p className="text-sm text-danger">No period covers today. Create the fiscal year under Periods.</p>
            )}
            {o.earlier_periods_open ? (
              <p className="mt-2 text-sm text-muted">{o.earlier_periods_open} earlier period(s) still open.</p>
            ) : null}
            {!o.has_chart ? <p className="mt-2 text-sm text-danger">There is no chart of accounts yet.</p> : null}
          </Card>
          <Card
            title="Automatic postings"
            actions={
              canOrganizationWide(me, "accounting.post_journal") && o.events.pending ? (
                <Button variant="secondary" disabled={post.isPending} onClick={() => post.mutate()}>
                  Post waiting now
                </Button>
              ) : null
            }
          >
            {post.error ? <ErrorNotice error={post.error} /> : null}
            <dl className="grid grid-cols-2 gap-2 text-sm">
              <dt className="text-muted">Posted</dt>
              <dd data-testid="events-posted">{o.events.posted}</dd>
              <dt className="text-muted">Waiting</dt>
              <dd data-testid="events-pending">{o.events.pending}</dd>
              <dt className="text-muted">Need attention</dt>
              <dd data-testid="events-failed">
                {o.events.failed ? (
                  <Link className="text-danger hover:underline" href="/erp/accounting/events?status=failed">
                    {o.events.failed}
                  </Link>
                ) : (
                  0
                )}
              </dd>
              <dt className="text-muted">Draft journals</dt>
              <dd>{o.draft_journals}</dd>
            </dl>
          </Card>
          <Card title="This month so far">
            <dl className="grid grid-cols-2 gap-2 text-sm">
              <dt className="text-muted">Revenue</dt>
              <dd className="text-right">
                <Amount value={o.month.revenue} />
              </dd>
              <dt className="text-muted">Gross profit</dt>
              <dd className="text-right">
                <Amount value={o.month.gross_profit} />
              </dd>
              <dt className="text-muted">Net profit</dt>
              <dd className="text-right">
                <Amount value={o.month.net_profit} strong />
              </dd>
            </dl>
            <p className="mt-3 text-xs text-muted">
              From posted journals only. See <Link className="text-blue hover:underline" href="/erp/accounting/reports">reports</Link>.
            </p>
          </Card>
        </div>
      )}
    </>
  );
}
