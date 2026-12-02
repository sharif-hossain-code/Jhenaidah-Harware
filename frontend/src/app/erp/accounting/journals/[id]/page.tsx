"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";

import { AccountingNav, Amount } from "@/components/accounting/nav";
import { JournalForm } from "@/components/accounting/journal-form";
import { BackLink, Facts } from "@/components/inventory/parts";
import { Badge, Button, Card, ErrorNotice, Field, Input, Loading, PageHeader, Table, Td } from "@/components/ui";
import { sourceLabel, type Journal } from "@/lib/accounting";
import { api } from "@/lib/api";
import { canOrganizationWide, formatDateTime } from "@/lib/permissions";
import { useMe } from "@/lib/session";

export default function JournalPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const client = useQueryClient();
  const { data: me } = useMe();
  const [editing, setEditing] = useState(false);
  const [reversing, setReversing] = useState(false);
  const [reason, setReason] = useState("");
  const [date, setDate] = useState("");
  const [intoClosed, setIntoClosed] = useState(false);
  const key = ["/accounting/journals/", id];
  const journal = useQuery({ queryKey: key, queryFn: () => api<Journal>(`/accounting/journals/${id}/`) });
  const refresh = (j?: Journal) => {
    if (j) client.setQueryData(key, j);
    void client.invalidateQueries({ queryKey: ["/accounting/journals/"] });
  };
  const post = useMutation({
    mutationFn: () => api<Journal>(`/accounting/journals/${id}/post/`, { method: "POST", body: { into_closed_period: intoClosed } }),
    onSuccess: refresh,
  });
  const reverse = useMutation({
    mutationFn: () => api<Journal>(`/accounting/journals/${id}/reverse/`, { method: "POST", body: { reason, date: date || null } }),
    onSuccess: (rev) => {
      // The original now shows "Reversed by"; drop every cached journal view.
      void client.invalidateQueries({ queryKey: ["/accounting/journals/"] });
      router.push(`/erp/accounting/journals/${rev.id}`);
    },
  });
  const remove = useMutation({
    mutationFn: () => api(`/accounting/journals/${id}/`, { method: "DELETE" }),
    onSuccess: () => router.push("/erp/accounting/journals"),
  });
  const j = journal.data;
  if (journal.error) return <ErrorNotice error={journal.error} />;
  if (!j) return <Loading />;
  const canPost = canOrganizationWide(me, "accounting.post_journal");
  const canClosed = canOrganizationWide(me, "accounting.lock_period");
  return (
    <>
      <BackLink href="/erp/accounting/journals">Journals</BackLink>
      <PageHeader
        title={j.number || "Draft journal"}
        description={j.memo}
        actions={
          <span data-testid="document-status">
            <Badge tone={j.status === "posted" ? "success" : "neutral"}>{j.status}</Badge>
          </span>
        }
      />
      <AccountingNav />
      <Facts
        items={[
          ["Date", j.date],
          ["Period", j.period_name],
          ["Source", j.kind === "manual" ? "Manual" : `${sourceLabel(j.source_type)} ${j.source_number}`],
          ["Total", <Amount key="t" value={j.total} />],
          ["Created by", j.created_by_name || "System"],
          ["Posted", j.posted_at ? `${formatDateTime(j.posted_at)} ${j.posted_by_name}` : "Not yet"],
          [
            "Reversal",
            j.reversal_of ? (
              <Link key="r" className="text-blue hover:underline" href={`/erp/accounting/journals/${j.reversal_of}`}>
                Reverses {j.reversal_of_number}
              </Link>
            ) : j.reversed_by ? (
              <Link key="r" className="text-blue hover:underline" href={`/erp/accounting/journals/${j.reversed_by}`}>
                Reversed by {j.reversed_by_number}
              </Link>
            ) : (
              "—"
            ),
          ],
        ]}
      />
      {editing ? (
        <Card title="Change draft">
          <JournalForm
            journal={j}
            onSaved={(saved) => {
              refresh(saved);
              setEditing(false);
            }}
          />
        </Card>
      ) : (
        <Card
          title="Lines"
          actions={
            canPost && j.status === "draft" ? (
              <span className="flex flex-wrap items-center gap-2">
                {canClosed ? (
                  <label className="flex items-center gap-1 text-xs">
                    <input type="checkbox" checked={intoClosed} onChange={(e) => setIntoClosed(e.target.checked)} />
                    Into a closed period
                  </label>
                ) : null}
                <Button variant="secondary" onClick={() => setEditing(true)}>
                  Edit
                </Button>
                <Button variant="secondary" disabled={remove.isPending} onClick={() => remove.mutate()}>
                  Delete draft
                </Button>
                <Button disabled={post.isPending} onClick={() => post.mutate()}>
                  Post
                </Button>
              </span>
            ) : canPost && j.status === "posted" && j.kind === "manual" && !j.reversed_by ? (
              <Button variant="secondary" onClick={() => setReversing(true)}>
                Reverse
              </Button>
            ) : null
          }
        >
          {post.error ? <ErrorNotice error={post.error} /> : null}
          {remove.error ? <ErrorNotice error={remove.error} /> : null}
          {reversing ? (
            <form
              className="mb-4 grid gap-3 rounded-md border border-border p-3 sm:grid-cols-3"
              onSubmit={(e) => {
                e.preventDefault();
                reverse.mutate();
              }}
            >
              {reverse.error ? (
                <div className="sm:col-span-3">
                  <ErrorNotice error={reverse.error} />
                </div>
              ) : null}
              <Field label="Reason" htmlFor="rev-reason">
                <Input id="rev-reason" value={reason} onChange={(e) => setReason(e.target.value)} required />
              </Field>
              <Field label="Reversal date" htmlFor="rev-date" hint="Blank for today">
                <Input id="rev-date" type="date" value={date} onChange={(e) => setDate(e.target.value)} />
              </Field>
              <div className="flex items-end gap-2">
                <Button type="submit" disabled={reverse.isPending || !reason.trim()}>
                  Post reversal
                </Button>
                <Button type="button" variant="secondary" onClick={() => setReversing(false)}>
                  Back
                </Button>
              </div>
            </form>
          ) : null}
          <Table head={["Account", "Description", "Branch", "Reference", "Debit", "Credit"]}>
            {(j.lines ?? []).map((l) => (
              <tr key={l.id}>
                <Td>
                  <span className="font-mono text-xs">{l.account_code}</span> {l.account_name}
                </Td>
                <Td>
                  <bdi>{l.description}</bdi>
                  {l.party_name ? <span className="block text-xs text-muted">{l.party_name}</span> : null}
                </Td>
                <Td>{l.branch_code || "—"}</Td>
                <Td className="font-mono text-xs">{l.reference || "—"}</Td>
                <Td className="text-right">{l.debit !== "0.0000" ? <Amount value={l.debit} /> : ""}</Td>
                <Td className="text-right">{l.credit !== "0.0000" ? <Amount value={l.credit} /> : ""}</Td>
              </tr>
            ))}
            <tr>
              <Td className="font-medium">Total</Td>
              <Td>{""}</Td>
              <Td>{""}</Td>
              <Td>{""}</Td>
              <Td className="text-right">
                <Amount value={j.debit_total} strong />
              </Td>
              <Td className="text-right">
                <Amount value={j.credit_total} strong />
              </Td>
            </tr>
          </Table>
        </Card>
      )}
    </>
  );
}
