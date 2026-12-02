"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";

import { BackLink, Facts, StatusBadge } from "@/components/inventory/parts";
import {
  Button,
  Card,
  ErrorNotice,
  Field,
  Input,
  Loading,
  PageHeader,
  Table,
  Td,
} from "@/components/ui";
import { api } from "@/lib/api";
import { formatPrice, formatQuantity } from "@/lib/decimal";
import { useWarehouses } from "@/lib/inventory";
import { canInBranch, canInWarehouse, formatDateTime } from "@/lib/permissions";
import {
  returnActions,
  type ReturnAction,
  type ReturnRequest,
} from "@/lib/returns";
import { useMe } from "@/lib/session";

const LABELS: Record<ReturnAction, string> = {
  authorise: "Authorise",
  reject: "Reject",
  cancel: "Cancel return",
  receive: "Goods received",
  refund: "Refund the customer",
  retry_refund: "Try the refund again",
};
const NOTES: Partial<
  Record<ReturnAction, { label: string; required: boolean }>
> = {
  authorise: { label: "Note", required: false },
  reject: { label: "Why is it rejected?", required: true },
  cancel: { label: "Why is it cancelled?", required: true },
};

export default function ReturnPage() {
  const { id } = useParams<{ id: string }>();
  const { data: me } = useMe();
  const warehouses = useWarehouses();
  const client = useQueryClient();
  const [asking, setAsking] = useState<ReturnAction | null>(null);
  const [note, setNote] = useState("");
  const rma = useQuery({
    queryKey: ["return-requests", id],
    queryFn: () => api<ReturnRequest>(`/return-requests/${id}/`),
  });
  const done = (r: ReturnRequest) => {
    client.setQueryData(["return-requests", id], r);
    client.invalidateQueries({ queryKey: ["return-requests"] });
    client.invalidateQueries({ queryKey: ["stock-levels"] });
    setAsking(null);
    setNote("");
  };
  const step = useMutation({
    mutationFn: ({
      name,
      body,
    }: {
      name: ReturnAction;
      body?: Record<string, string>;
    }) =>
      api<ReturnRequest>(
        `/return-requests/${id}/${name === "retry_refund" ? "refund" : name}/`,
        { method: "POST", body: body ?? {} },
      ),
    onSuccess: done,
  });
  const inspect = useMutation({
    mutationFn: ({
      line,
      disposition,
    }: {
      line: string;
      disposition: string;
    }) =>
      api<ReturnRequest>(`/return-requests/${id}/inspect/`, {
        method: "POST",
        body: { line, disposition },
      }),
    onSuccess: done,
  });
  if (rma.isPending) return <Loading />;
  if (rma.error) return <ErrorNotice error={rma.error} />;
  const r = rma.data;
  const warehouse = (warehouses.data ?? []).find(
    (w) => w.id === r.warehouse,
  ) ?? { id: r.warehouse, branch: r.branch };
  const can = {
    create: canInBranch(me, "sales.create", r.branch),
    refund: canInBranch(me, "sales.refund", r.branch),
    receive: canInWarehouse(me, "inventory.receive", warehouse),
  };
  const canInspect = canInWarehouse(me, "inventory.approve", warehouse);
  const actions = returnActions(r, can);
  const ask = asking ? NOTES[asking] : undefined;
  const run = (name: ReturnAction) =>
    NOTES[name] ? setAsking(name) : step.mutate({ name });

  return (
    <>
      <BackLink href="/erp/returns">Online returns</BackLink>
      <PageHeader
        title={`Return ${r.number}`}
        description={`${r.customer_name} · order ${r.order_number} · ${r.branch_code}, goods back to ${r.warehouse_code}`}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <span data-testid="return-status">
              <StatusBadge status={r.status} label={r.status_label} main />
            </span>
            {actions.map((name) => (
              <Button
                key={name}
                variant={
                  ["reject", "cancel"].includes(name) ? "secondary" : "primary"
                }
                disabled={step.isPending}
                onClick={() => run(name)}
              >
                {LABELS[name]}
              </Button>
            ))}
          </div>
        }
      />
      <ErrorNotice error={step.error ?? inspect.error} />
      {asking && ask ? (
        <div className="mb-4">
          <Card>
            <form
              className="flex flex-wrap items-end gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                if (!ask.required || note.trim())
                  step.mutate({ name: asking, body: { note: note.trim() } });
              }}
            >
              <div className="min-w-64 flex-1">
                <Field label={ask.label} htmlFor="return-step-note">
                  <Input
                    id="return-step-note"
                    value={note}
                    maxLength={300}
                    onChange={(e) => setNote(e.target.value)}
                    autoFocus
                  />
                </Field>
              </div>
              <Button
                type="submit"
                disabled={step.isPending || (ask.required && !note.trim())}
              >
                {LABELS[asking]}
              </Button>
              <Button
                type="button"
                variant="secondary"
                onClick={() => setAsking(null)}
              >
                Back
              </Button>
            </form>
          </Card>
        </div>
      ) : null}
      <Facts
        items={[
          [
            "Order",
            <Link
              key="o"
              className="text-blue hover:underline"
              href={`/erp/online-orders/${r.order}`}
            >
              {r.order_number}
            </Link>,
          ],
          ["Reason", r.reason_label],
          ["Note", r.note || null],
          ["Value", formatPrice(r.total)],
          [
            "Policy when asked",
            r.policy_snapshot.window_days !== undefined
              ? `${r.policy_snapshot.window_days} days from hand-over`
              : null,
          ],
          [
            "Asked by",
            `${r.requested_by_name ?? "—"}, ${formatDateTime(r.created_at)}`,
          ],
          [
            "Decision",
            r.decided_at
              ? `${r.decided_by_name ?? "—"}, ${formatDateTime(r.decided_at)}${r.decision_note ? ` (${r.decision_note})` : ""}`
              : r.decision_note || null,
          ],
          [
            "Received",
            r.received_at
              ? `${r.received_by_name ?? "—"}, ${formatDateTime(r.received_at)}`
              : null,
          ],
          [
            "Refund",
            r.refunded_at
              ? `${r.refund_status_label ?? "Not sent"}, ${formatDateTime(r.refunded_at)}`
              : null,
          ],
        ]}
      />
      <Card title="Goods">
        <Table head={["Item", "Quantity", "Value", "Inspection", ""]}>
          {r.lines.map((l) => (
            <tr key={l.id}>
              <Td>
                {l.description}
                <span className="block font-mono text-xs text-muted">
                  {l.sku}
                </span>
              </Td>
              <Td>
                {formatQuantity(l.quantity)} {l.unit_code}
              </Td>
              <Td>{formatPrice(l.amount)}</Td>
              <Td>
                {l.disposition ? (
                  <StatusBadge
                    status={l.disposition}
                    label={l.disposition_label}
                  />
                ) : (
                  <span className="text-xs text-muted">Not received yet</span>
                )}
                {l.disposition_by ? (
                  <span className="block text-xs text-muted">
                    {l.disposition_by}
                  </span>
                ) : null}
              </Td>
              <Td className="text-right">
                {l.disposition === "pending" && canInspect ? (
                  <span className="inline-flex gap-2">
                    <Button
                      variant="secondary"
                      disabled={inspect.isPending}
                      onClick={() =>
                        inspect.mutate({ line: l.id, disposition: "restocked" })
                      }
                    >
                      Back to stock
                    </Button>
                    <Button
                      variant="ghost"
                      disabled={inspect.isPending}
                      onClick={() =>
                        inspect.mutate({ line: l.id, disposition: "damaged" })
                      }
                    >
                      Damaged
                    </Button>
                  </span>
                ) : null}
              </Td>
            </tr>
          ))}
        </Table>
        {r.status === "received" &&
        r.lines.some((l) => l.disposition === "pending") ? (
          <p className="mt-3 text-sm text-muted">
            The goods are in quarantine, out of sellable stock. Inspect every
            line before refunding.
          </p>
        ) : null}
      </Card>
    </>
  );
}
