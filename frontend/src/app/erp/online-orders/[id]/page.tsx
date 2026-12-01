"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useParams } from "next/navigation";
import { useRef, useState, type ReactNode } from "react";

import { BackLink, Facts, StatusBadge } from "@/components/inventory/parts";
import { Button, Card, ErrorNotice, Field, Input, Loading, PageHeader, Table, Td } from "@/components/ui";
import { api } from "@/lib/api";
import { formatPrice, formatQuantity } from "@/lib/decimal";
import { staffActions, type StaffOnlineOrder } from "@/lib/online-orders";
import { canInBranch, formatDateTime } from "@/lib/permissions";
import { useMe } from "@/lib/session";

function ReasonForm({
  label,
  button,
  danger,
  pending,
  onSubmit,
  onCancel,
}: {
  label: string;
  button: string;
  danger?: boolean;
  pending: boolean;
  onSubmit: (reason: string) => void;
  onCancel: () => void;
}) {
  const [reason, setReason] = useState("");
  return (
    <form
      className="space-y-3"
      onSubmit={(e) => {
        e.preventDefault();
        if (reason.trim()) onSubmit(reason.trim());
      }}
    >
      <Field label={label} htmlFor="action-reason">
        <Input id="action-reason" value={reason} maxLength={200} onChange={(e) => setReason(e.target.value)} required />
      </Field>
      <div className="flex gap-2">
        <Button type="submit" variant={danger ? "danger" : "primary"} disabled={pending || !reason.trim()}>
          {button}
        </Button>
        <Button type="button" variant="secondary" onClick={onCancel}>
          Back
        </Button>
      </div>
    </form>
  );
}

export default function OnlineOrderPage() {
  const { id } = useParams<{ id: string }>();
  const { data: me } = useMe();
  const client = useQueryClient();
  const order = useQuery({ queryKey: ["online-orders", id], queryFn: () => api<StaffOnlineOrder>(`/online-orders/${id}/`) });
  const [mode, setMode] = useState<"refund" | "cancel" | null>(null);
  // One key per refund attempt, so a double click or a retry cannot refund twice.
  const refundKey = useRef(crypto.randomUUID());
  const act = useMutation({
    mutationFn: ({ path, body }: { path: string; body?: unknown }) =>
      api<StaffOnlineOrder>(`/online-orders/${id}/${path}/`, { method: "POST", body }),
    onSuccess: (data) => {
      client.setQueryData(["online-orders", id], data);
      void client.invalidateQueries({ queryKey: ["online-orders"], exact: false });
      setMode(null);
      refundKey.current = crypto.randomUUID();
    },
  });

  if (order.isPending) return <Loading />;
  if (order.error) return <ErrorNotice error={order.error} />;
  const o = order.data;
  const allowed = staffActions(o);
  const can = (code: string) => canInBranch(me, code, o.branch);
  const address = Object.values(o.delivery_address ?? {}).filter(Boolean).join(", ");

  return (
    <>
      <BackLink href="/erp/online-orders">Online orders</BackLink>
      <PageHeader
        title={`Online order ${o.number}`}
        actions={
          <div className="flex flex-wrap items-center gap-2" data-testid="document-status">
            <StatusBadge status={o.status} label={o.status_label} />
            <StatusBadge status={o.payment_status} label={o.payment_status_label} />
            <StatusBadge status={o.fulfilment_status} label={o.fulfilment_status_label} />
          </div>
        }
      />
      <div className="grid grid-cols-[minmax(0,1fr)] gap-4 xl:grid-cols-[minmax(0,1fr)_22rem]">
        <div className="space-y-4">
          <Card>
            <Facts
              items={[
                ["Method", o.fulfilment_method === "pickup" ? `Pickup at ${o.warehouse.name} (${o.warehouse_code})` : `Delivery from ${o.warehouse_code}`],
                ["Branch", o.branch_code],
                [
                  "Customer",
                  <span key="c">
                    <bdi>{o.contact_name}</bdi> · <bdi>{o.contact_phone}</bdi> · <bdi>{o.contact_email}</bdi>
                  </span>,
                ],
                ["Account", o.account_email ? `${o.account_email}${o.customer_code ? ` (customer ${o.customer_code})` : ""}` : "Guest"],
                ["Prices", o.price_type],
                ...(o.fulfilment_method === "delivery" ? ([["Address", <bdi key="a">{address || "—"}</bdi>]] as [string, ReactNode][]) : []),
                ...(o.note ? ([["Note", <bdi key="n">{o.note}</bdi>]] as [string, ReactNode][]) : []),
                ["Language", o.language === "ar" ? "Arabic" : "English"],
                ["Placed", formatDateTime(o.created_at)],
                ["Pay by", formatDateTime(o.expires_at)],
                ["Handed over", o.fulfilled_at ? `${formatDateTime(o.fulfilled_at)} by ${o.fulfilled_by ?? "—"}` : "—"],
                ...(o.cancelled_at
                  ? ([["Cancelled", `${formatDateTime(o.cancelled_at)} by ${o.cancelled_by ?? "the customer or the system"}: ${o.cancel_reason}`]] as [string, string][])
                  : []),
              ]}
            />
          </Card>
          <Card title="Items">
            <Table head={["SKU", "Item", "Quantity", "Price", "Total"]}>
              {o.lines.map((l) => (
                <tr key={l.line_no}>
                  <Td className="font-mono text-xs">{l.sku}</Td>
                  <Td>{l.name}</Td>
                  <Td>
                    {formatQuantity(l.quantity)} {l.unit_code}
                  </Td>
                  <Td>{formatPrice(l.unit_price)}</Td>
                  <Td className="font-medium">{formatPrice(l.line_total)}</Td>
                </tr>
              ))}
            </Table>
            <dl className="mt-3 grid grid-cols-[auto_auto] justify-end gap-x-6 gap-y-1 text-sm">
              <dt>Subtotal</dt>
              <dd className="text-end">{formatPrice(o.subtotal)}</dd>
              <dt>Delivery</dt>
              <dd className="text-end">{formatPrice(o.delivery_fee)}</dd>
              <dt className="font-semibold">Total</dt>
              <dd className="text-end font-semibold" data-testid="order-total">
                {o.currency} {formatPrice(o.total)}
              </dd>
              <dt>Paid</dt>
              <dd className="text-end">{formatPrice(o.paid_total)}</dd>
              <dt>Refunded</dt>
              <dd className="text-end" data-testid="refunded-total">
                {formatPrice(o.refunded_total)}
              </dd>
            </dl>
          </Card>
          <Card title="Payments">
            {o.payments.length === 0 ? (
              <p className="text-sm text-muted">No payment started yet.</p>
            ) : (
              <Table head={["Provider", "Reference", "Status", "Amount", "Refunded", "Pays this order", "Started"]}>
                {o.payments.map((p) => (
                  <tr key={p.id}>
                    <Td>{p.provider}</Td>
                    <Td className="font-mono text-xs">{p.provider_reference}</Td>
                    <Td>
                      <StatusBadge status={p.status} label={p.status} />
                      {p.failure_reason ? <span className="block text-xs text-muted">{p.failure_reason}</span> : null}
                    </Td>
                    <Td>{formatPrice(p.amount)}</Td>
                    <Td>{formatPrice(p.refunded_amount)}</Td>
                    <Td>{p.applied_to_order ? "Yes" : "No"}</Td>
                    <Td className="whitespace-nowrap text-xs">{formatDateTime(p.created_at)}</Td>
                  </tr>
                ))}
              </Table>
            )}
          </Card>
          {o.refunds.length > 0 ? (
            <Card title="Refunds">
              <Table head={["Status", "Amount", "Reason", "Requested by", "Requested", "Completed"]}>
                {o.refunds.map((r) => (
                  <tr key={r.id}>
                    <Td>
                      <StatusBadge status={r.status} label={r.status} />
                      {r.failure_reason ? <span className="block text-xs text-muted">{r.failure_reason}</span> : null}
                    </Td>
                    <Td>{formatPrice(r.amount)}</Td>
                    <Td>{r.reason}</Td>
                    <Td>{r.requested_by}</Td>
                    <Td className="whitespace-nowrap text-xs">{formatDateTime(r.created_at)}</Td>
                    <Td className="whitespace-nowrap text-xs">{formatDateTime(r.completed_at)}</Td>
                  </tr>
                ))}
              </Table>
            </Card>
          ) : null}
          {o.notifications.length > 0 ? (
            <Card title="Customer messages">
              <Table head={["Message", "To", "Status"]}>
                {o.notifications.map((n) => (
                  <tr key={`${n.kind}-${n.recipient}`}>
                    <Td>{n.kind.replace(/_/g, " ")}</Td>
                    <Td>{n.recipient}</Td>
                    <Td>
                      {n.status}
                      {n.error ? <span className="block text-xs text-danger">{n.error}</span> : null}
                    </Td>
                  </tr>
                ))}
              </Table>
            </Card>
          ) : null}
        </div>
        <Card title="Actions">
          <div className="space-y-3">
            {act.error ? <ErrorNotice error={act.error} /> : null}
            {mode === "refund" ? (
              <ReasonForm
                label="Reason for the refund"
                button={`Refund ${o.currency} ${formatPrice(o.paid_total)}`}
                danger
                pending={act.isPending}
                onCancel={() => setMode(null)}
                onSubmit={(reason) => act.mutate({ path: "refund", body: { reason, idempotency_key: refundKey.current } })}
              />
            ) : mode === "cancel" ? (
              <ReasonForm
                label="Reason for cancelling"
                button="Cancel order"
                danger
                pending={act.isPending}
                onCancel={() => setMode(null)}
                onSubmit={(reason) => act.mutate({ path: "cancel", body: { reason } })}
              />
            ) : (
              <div className="flex flex-col gap-2">
                {allowed.ready && can("orders.fulfil") ? (
                  <Button disabled={act.isPending} onClick={() => act.mutate({ path: "ready" })}>
                    Mark ready for pickup
                  </Button>
                ) : null}
                {allowed.handOver && can("orders.fulfil") ? (
                  <Button disabled={act.isPending} onClick={() => act.mutate({ path: "hand-over" })}>
                    Hand over to customer
                  </Button>
                ) : null}
                {allowed.refund && can("sales.refund") ? (
                  <Button variant="secondary" onClick={() => setMode("refund")}>
                    Refund payment
                  </Button>
                ) : null}
                {allowed.cancel && can("sales.cancel") ? (
                  <Button variant="secondary" onClick={() => setMode("cancel")}>
                    Cancel order
                  </Button>
                ) : null}
                {!Object.values(allowed).some(Boolean) ? <p className="text-sm text-muted">Nothing to do for this order.</p> : null}
                {o.fulfilment_method === "delivery" && o.status === "confirmed" ? (
                  <p className="text-xs text-muted">Delivery dispatch arrives with the delivery module (Phase 6). The stock stays reserved for this order.</p>
                ) : null}
              </div>
            )}
          </div>
        </Card>
      </div>
    </>
  );
}
