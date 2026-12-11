"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { Suspense, useState } from "react";

import { AccountingNav } from "@/components/accounting/nav";
import { Pager, usePageInRange } from "@/components/erp/pager";
import { Badge, Button, Card, EmptyState, ErrorNotice, Field, Input, Loading, PageHeader, Select, Table, Td } from "@/components/ui";
import { eventTone, type PostingEvent } from "@/lib/accounting";
import { api, type Paginated } from "@/lib/api";
import { canOrganizationWide, formatDateTime } from "@/lib/permissions";
import { useMe } from "@/lib/session";
import { useUrlPage, useUrlState } from "@/lib/url-state";

function Retry({ event, onDone }: { event: PostingEvent; onDone: () => void }) {
  const { data: me } = useMe();
  const [open, setOpen] = useState(false);
  const [postOn, setPostOn] = useState("");
  const [intoClosed, setIntoClosed] = useState(false);
  const retry = useMutation({
    mutationFn: () =>
      api<PostingEvent>(`/accounting/events/${event.id}/retry/`, {
        method: "POST",
        body: { post_on: postOn || null, into_closed_period: intoClosed },
      }),
    onSuccess: () => {
      setOpen(false);
      onDone();
    },
  });
  const mayMove = canOrganizationWide(me, "accounting.lock_period");
  if (!open)
    return (
      <Button variant="secondary" onClick={() => (mayMove ? setOpen(true) : retry.mutate())} disabled={retry.isPending}>
        Retry
      </Button>
    );
  return (
    <form
      className="space-y-2"
      onSubmit={(e) => {
        e.preventDefault();
        retry.mutate();
      }}
    >
      {retry.error ? <ErrorNotice error={retry.error} /> : null}
      <Field label="Post on another date" htmlFor={`post-on-${event.id}`} hint="Blank keeps the original date">
        <Input id={`post-on-${event.id}`} type="date" value={postOn} onChange={(e) => setPostOn(e.target.value)} />
      </Field>
      <label className="flex items-center gap-2 text-xs">
        <input type="checkbox" checked={intoClosed} onChange={(e) => setIntoClosed(e.target.checked)} />
        Allow a closed period
      </label>
      <span className="flex gap-2">
        <Button type="submit" disabled={retry.isPending}>
          Post
        </Button>
        <Button type="button" variant="secondary" onClick={() => setOpen(false)}>
          Back
        </Button>
      </span>
    </form>
  );
}

function Events() {
  const { data: me } = useMe();
  const client = useQueryClient();
  const [status, setStatus] = useUrlState("status");
  const [page, setPage] = useUrlPage();
  const events = useQuery({ placeholderData: keepPreviousData,
    queryKey: ["/accounting/events/", status, page],
    queryFn: () => api<Paginated<PostingEvent>>("/accounting/events/", { params: { status, page: String(page) } }),
  });
  usePageInRange(events, page, setPage);
  const postAll = useMutation({
    mutationFn: () => api<Record<string, number>>("/accounting/events/post-pending/", { method: "POST" }),
    onSuccess: () => void client.invalidateQueries({ queryKey: ["/accounting/events/"] }),
  });
  const canPost = canOrganizationWide(me, "accounting.post_journal");
  return (
    <>
      <PageHeader
        title="Automatic postings"
        description="Each sale, payment, stock change, delivery and supplier bill becomes one journal. Events that could not post wait here until the cause is fixed."
        actions={
          canPost ? (
            <Button variant="secondary" disabled={postAll.isPending} onClick={() => postAll.mutate()}>
              Post waiting now
            </Button>
          ) : null
        }
      />
      <AccountingNav />
      <Card>
        {postAll.error ? <ErrorNotice error={postAll.error} /> : null}
        <div className="mb-4 max-w-xs">
          <Field label="Status" htmlFor="ev-status">
            <Select
              id="ev-status"
              value={status}
              onChange={(e) => {
                setStatus(e.target.value);
                setPage(1);
              }}
            >
              <option value="">All</option>
              <option value="failed">Needs attention</option>
              <option value="pending">Waiting to post</option>
              <option value="posted">Posted</option>
              <option value="skipped">Nothing to post</option>
            </Select>
          </Field>
        </div>
        {events.error ? <ErrorNotice error={events.error} /> : null}
        {!events.data ? (
          <Loading />
        ) : events.data.results.length === 0 ? (
          <EmptyState>Nothing here.</EmptyState>
        ) : (
          <>
            <Table stale={events.isPlaceholderData} head={["Event", "Document", "Happened", "Status", "Journal", ""]}>
              {events.data.results.map((ev) => (
                <tr key={ev.id}>
                  <Td>{ev.kind_label}</Td>
                  <Td className="font-mono text-xs">{ev.source_number || "—"}</Td>
                  <Td className="whitespace-nowrap text-xs">
                    {formatDateTime(ev.occurred_at)}
                    {ev.post_on ? <span className="block text-muted">Post on {ev.post_on}</span> : null}
                  </Td>
                  <Td>
                    <Badge tone={eventTone(ev.status)}>{ev.status}</Badge>
                    {ev.error ? <span className="mt-1 block max-w-xs text-xs text-danger">{ev.error}</span> : null}
                  </Td>
                  <Td className="font-mono text-xs">
                    {ev.journal ? (
                      <Link className="text-blue hover:underline" href={`/erp/accounting/journals/${ev.journal}`}>
                        {ev.journal_number}
                      </Link>
                    ) : (
                      "—"
                    )}
                  </Td>
                  <Td>
                    {ev.status === "failed" && canPost ? (
                      <Retry event={ev} onDone={() => void client.invalidateQueries({ queryKey: ["/accounting/events/"] })} />
                    ) : null}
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

export default function EventsPage() {
  return (
    <Suspense fallback={<Loading />}>
      <Events />
    </Suspense>
  );
}
