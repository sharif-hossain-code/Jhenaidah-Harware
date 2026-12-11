"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";

import { Pager, usePageInRange } from "@/components/erp/pager";
import { Card, EmptyState, ErrorNotice, Input, Loading, PageHeader, Table, Td } from "@/components/ui";
import { api, type Paginated } from "@/lib/api";
import { formatDateTime } from "@/lib/permissions";
import type { AuditEvent } from "@/lib/types";
import { useUrlPage, useUrlState } from "@/lib/url-state";

export default function AuditPage() {
  const [action, setAction] = useUrlState("action");
  const [page, setPage] = useUrlPage();
  const events = useQuery({ placeholderData: keepPreviousData,
    queryKey: ["audit-events", action, page],
    queryFn: () => api<Paginated<AuditEvent>>("/audit-events/", { params: { action, page: String(page) } }),
  });
  usePageInRange(events, page, setPage);

  return (
    <>
      <PageHeader title="Audit log" description="Who did what, and when. Entries cannot be edited or deleted." />
      <Card>
        <div className="mb-4 max-w-xs">
          <label htmlFor="action-filter" className="mb-1 block text-sm font-medium">
            Action starts with
          </label>
          <Input
            id="action-filter"
            placeholder="e.g. auth. or role."
            value={action}
            onChange={(e) => {
              setAction(e.target.value.trim());
              setPage(1);
            }}
          />
        </div>
        {events.isPending ? (
          <Loading />
        ) : events.error ? (
          <ErrorNotice error={events.error} />
        ) : events.data.results.length === 0 ? (
          <EmptyState>No events match.</EmptyState>
        ) : (
          <>
            <Table stale={events.isPlaceholderData} head={["When (Qatar time)", "Action", "By", "Entity", "Details"]}>
              {events.data.results.map((e) => (
                <tr key={e.id}>
                  <Td className="whitespace-nowrap">{formatDateTime(e.occurred_at)}</Td>
                  <Td className="font-mono text-xs">{e.action}</Td>
                  <Td>{e.actor_label || "—"}</Td>
                  <Td className="text-xs text-muted">{e.entity_type || "—"}</Td>
                  <Td>
                    {Object.keys(e.metadata).length > 0 ? (
                      <details>
                        <summary className="cursor-pointer text-xs text-blue">Show</summary>
                        <pre className="mt-1 max-w-md overflow-x-auto whitespace-pre-wrap text-xs">
                          {JSON.stringify(e.metadata, null, 2)}
                        </pre>
                        <p className="mt-1 font-mono text-[10px] text-muted">request {e.request_id || "—"}</p>
                      </details>
                    ) : (
                      "—"
                    )}
                  </Td>
                </tr>
              ))}
            </Table>
            <Pager page={page} count={events.data.count} onChange={setPage} />
          </>
        )}
      </Card>
    </>
  );
}
