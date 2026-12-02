"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";

import { BackLink, Facts, StatusBadge } from "@/components/inventory/parts";
import { DocumentForm } from "@/components/orders/document-form";
import { LinesTable, Totals } from "@/components/orders/parts";
import { Badge, Button, Card, ErrorNotice, Field, Input, Loading, PageHeader } from "@/components/ui";
import { api } from "@/lib/api";
import { quotationActions, type Quotation, type QuotationAction, type SalesOrder } from "@/lib/orders";
import { canInBranch, formatDateTime } from "@/lib/permissions";
import { useMe } from "@/lib/session";

const LABELS: Record<QuotationAction, string> = {
  edit: "Edit",
  submit: "Submit",
  approve: "Approve",
  reject: "Reject",
  revise: "Back to draft",
  accept: "Customer accepted",
  convert: "Convert to sales order",
  cancel: "Cancel quotation",
};
// Steps that need a written reason or note first.
const ASKS: Partial<Record<QuotationAction, { label: string; field: string; required: boolean }>> = {
  approve: { label: "Approval note", field: "note", required: false },
  reject: { label: "Why is it rejected?", field: "reason", required: true },
  cancel: { label: "Why is it cancelled?", field: "reason", required: true },
  accept: { label: "Customer's order reference", field: "customer_reference", required: false },
};

export default function QuotationPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const { data: me } = useMe();
  const client = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [asking, setAsking] = useState<QuotationAction | null>(null);
  const [text, setText] = useState("");
  const quotation = useQuery({ queryKey: ["quotations", id], queryFn: () => api<Quotation>(`/quotations/${id}/`) });
  const step = useMutation({
    mutationFn: ({ name, body }: { name: QuotationAction; body?: Record<string, string> }): Promise<Quotation | SalesOrder> =>
      name === "convert"
        ? api<SalesOrder>(`/quotations/${id}/convert/`, { method: "POST" })
        : api<Quotation>(`/quotations/${id}/${name}/`, { method: "POST", body: body ?? {} }),
    onSuccess: (doc, { name }) => {
      client.invalidateQueries({ queryKey: ["quotations"] });
      setAsking(null);
      setText("");
      if (name === "convert") {
        client.invalidateQueries({ queryKey: ["sales-orders"] });
        router.push(`/erp/sales-orders/${doc.id}`);
      } else client.setQueryData(["quotations", id], doc as Quotation);
    },
  });
  if (quotation.isPending) return <Loading />;
  if (quotation.error) return <ErrorNotice error={quotation.error} />;
  const q = quotation.data;
  const can = { create: canInBranch(me, "sales.create", q.branch), approve: canInBranch(me, "sales.approve", q.branch) };
  const actions = quotationActions(q, can);
  const ask = asking ? ASKS[asking] : undefined;

  function run(name: QuotationAction) {
    if (name === "edit") return setEditing(true);
    if (ASKS[name]) return setAsking(name);
    step.mutate({ name });
  }

  return (
    <>
      <BackLink href="/erp/quotations">Quotations</BackLink>
      <PageHeader
        title={`Quotation ${q.number}`}
        description={`${q.customer_code} · ${q.customer_name}${q.project_name ? ` · ${q.project_name}` : ""} · ${q.branch_code}`}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge status={q.status} label={q.status_label} main />
            {q.is_expired && !["converted", "cancelled"].includes(q.status) ? <Badge tone="danger">Expired</Badge> : null}
            <a className="text-sm text-blue hover:underline" href={`/api/v1/quotations/${q.id}/pdf/`} target="_blank" rel="noreferrer">
              PDF
            </a>
            {actions.map((name) => (
              <Button key={name} variant={["cancel", "reject", "revise", "edit"].includes(name) ? "secondary" : "primary"} disabled={step.isPending} onClick={() => run(name)}>
                {LABELS[name]}
              </Button>
            ))}
          </div>
        }
      />
      <ErrorNotice error={step.error} />
      {asking && ask ? (
        <div className="mb-4">
          <Card>
            <form
              className="flex flex-wrap items-end gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                if (!ask.required || text.trim()) step.mutate({ name: asking, body: { [ask.field]: text.trim() } });
              }}
            >
              <div className="min-w-64 flex-1">
                <Field label={ask.label} htmlFor="quotation-step-text">
                  <Input id="quotation-step-text" value={text} onChange={(e) => setText(e.target.value)} autoFocus />
                </Field>
              </div>
              <Button type="submit" disabled={step.isPending || (ask.required && !text.trim())}>
                {LABELS[asking]}
              </Button>
              <Button type="button" variant="secondary" onClick={() => setAsking(null)}>
                Back
              </Button>
            </form>
          </Card>
        </div>
      ) : null}
      {editing ? <DocumentForm kind="quotation" quotation={q} onCancel={() => setEditing(false)} /> : null}
      <Facts
        items={[
          ["Valid until", q.valid_until],
          ["Payment terms", `${q.payment_terms_days} days`],
          ["Contact", q.contact_name || null],
          ["Deliver to", q.address_text || null],
          ["Customer reference", q.customer_reference || null],
          ["Prepared by", `${q.created_by_name}, ${formatDateTime(q.created_at)}`],
          ["Approval", q.approved_by_name ? `${q.approved_by_name}, ${formatDateTime(q.approved_at)}${q.approval_note ? ` (${q.approval_note})` : ""}` : q.needs_approval ? "Needs a manager" : "Within price rules"],
          [
            "Sales order",
            q.sales_order ? (
              <Link className="text-blue hover:underline" href={`/erp/sales-orders/${q.sales_order}`}>
                {q.sales_order_number}
              </Link>
            ) : null,
          ],
        ]}
      />
      {q.rejected_reason ? <p className="mb-4 text-sm text-danger">Rejected: {q.rejected_reason}</p> : null}
      {q.cancelled_reason ? <p className="mb-4 text-sm text-danger">Cancelled: {q.cancelled_reason}</p> : null}
      <Card title="Lines">
        <LinesTable
          lines={q.lines}
          currency={q.currency}
          extra={[{ head: "Approval", cell: (l) => (l.needs_approval ? <Badge tone="info">Needs approval</Badge> : null) }]}
        />
        <Totals doc={q} />
        {q.terms ? <p className="mt-4 whitespace-pre-line text-sm">{q.terms}</p> : null}
      </Card>
    </>
  );
}
