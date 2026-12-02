"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useRef, useState, type ReactNode } from "react";

import { BackLink, Facts, StatusBadge } from "@/components/inventory/parts";
import { OrderReturns } from "@/components/returns/order-returns";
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
import { staffActions, type StaffOnlineOrder } from "@/lib/online-orders";
import { canInBranch, canInWarehouse, formatDateTime } from "@/lib/permissions";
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
        <Input
          id="action-reason"
          value={reason}
          maxLength={200}
          onChange={(e) => setReason(e.target.value)}
          required
        />
      </Field>
      <div className="flex gap-2">
        <Button
          type="submit"
          variant={danger ? "danger" : "primary"}
          disabled={pending || !reason.trim()}
        >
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
  const router = useRouter();
  const client = useQueryClient();
  const order = useQuery({
    queryKey: ["online-orders", id],
    queryFn: () => api<StaffOnlineOrder>(`/online-orders/${id}/`),
  });
  const [mode, setMode] = useState<"refund" | "cancel" | null>(null);
  // One key per refund attempt, so a double click or a retry cannot refund twice.
  const refundKey = useRef(crypto.randomUUID());
  const start = useMutation({
    mutationFn: (kind: "pick" | "plan") =>
      api<{ id: string }>(kind === "pick" ? "/pick-lists/" : "/deliveries/", {
        method: "POST",
        body: { order: id },
      }).then((r) => ({ kind, id: r.id })),
    onSuccess: ({ kind, id: target }) => {
      void client.invalidateQueries({
        queryKey: ["online-orders"],
        exact: false,
      });
      router.push(
        kind === "pick"
          ? `/erp/pick-lists/${target}`
          : `/erp/deliveries/${target}`,
      );
    },
  });
  const act = useMutation({
    mutationFn: ({ path, body }: { path: string; body?: unknown }) =>
      api<StaffOnlineOrder>(`/online-orders/${id}/${path}/`, {
        method: "POST",
        body,
      }),
    onSuccess: (data) => {
      client.setQueryData(["online-orders", id], data);
      void client.invalidateQueries({
        queryKey: ["online-orders"],
        exact: false,
      });
      setMode(null);
      refundKey.current = crypto.randomUUID();
    },
  });

  if (order.isPending) return <Loading />;
  if (order.error) return <ErrorNotice error={order.error} />;
  const o = order.data;
  const allowed = staffActions(o);
  const can = (code: string) => canInBranch(me, code, o.branch);
  // Delivery steps are allowed in the fulfilling warehouse or the order's branch (UI hint).
  const canDelivery = (code: string) =>
    can(code) ||
    canInWarehouse(me, code, {
      id: o.warehouse_id,
      branch: o.warehouse_branch,
    });
  const address = Object.values(o.delivery_address ?? {})
    .filter(Boolean)
    .join(", ");

  return (
    <>
      <BackLink href="/erp/online-orders">Online orders</BackLink>
      <PageHeader
        title={`Online order ${o.number}`}
        actions={
          <div
            className="flex flex-wrap items-center gap-2"
            data-testid="document-status"
          >
            <StatusBadge status={o.status} label={o.status_label} />
            <StatusBadge
              status={o.payment_status}
              label={o.payment_status_label}
            />
            <StatusBadge
              status={o.fulfilment_status}
              label={o.fulfilment_status_label}
            />
          </div>
        }
      />
      <div className="grid grid-cols-[minmax(0,1fr)] gap-4 xl:grid-cols-[minmax(0,1fr)_22rem]">
        <div className="space-y-4">
          <Card>
            <Facts
              items={[
                [
                  "Method",
                  o.fulfilment_method === "pickup"
                    ? `Pickup at ${o.warehouse.name} (${o.warehouse_code})`
                    : `Delivery from ${o.warehouse_code}`,
                ],
                ["Branch", o.branch_code],
                [
                  "Customer",
                  <span key="c">
                    <bdi>{o.contact_name}</bdi> · <bdi>{o.contact_phone}</bdi> ·{" "}
                    <bdi>{o.contact_email}</bdi>
                  </span>,
                ],
                [
                  "Account",
                  o.account_email
                    ? `${o.account_email}${o.customer_code ? ` (customer ${o.customer_code})` : ""}`
                    : "Guest",
                ],
                ["Prices", o.price_type],
                ...(o.fulfilment_method === "delivery"
                  ? ([["Address", <bdi key="a">{address || "—"}</bdi>]] as [
                      string,
                      ReactNode,
                    ][])
                  : []),
                ...(o.note
                  ? ([["Note", <bdi key="n">{o.note}</bdi>]] as [
                      string,
                      ReactNode,
                    ][])
                  : []),
                ["Language", o.language === "ar" ? "Arabic" : "English"],
                ["Placed", formatDateTime(o.created_at)],
                ["Pay by", formatDateTime(o.expires_at)],
                [
                  "Handed over",
                  o.fulfilled_at
                    ? `${formatDateTime(o.fulfilled_at)} by ${o.fulfilled_by ?? "—"}`
                    : "—",
                ],
                ...(o.cancelled_at
                  ? ([
                      [
                        "Cancelled",
                        `${formatDateTime(o.cancelled_at)} by ${o.cancelled_by ?? "the customer or the system"}: ${o.cancel_reason}`,
                      ],
                    ] as [string, string][])
                  : []),
              ]}
            />
          </Card>
          <Card title="Items">
            <Table
              head={[
                "SKU",
                "Item",
                "Quantity",
                ...(o.fulfilment_method === "delivery"
                  ? ["Picked", "Delivered"]
                  : []),
                "Price",
                "Total",
              ]}
            >
              {o.lines.map((l) => (
                <tr key={l.line_no}>
                  <Td className="font-mono text-xs">{l.sku}</Td>
                  <Td>{l.name}</Td>
                  <Td>
                    {formatQuantity(l.quantity)} {l.unit_code}
                    {l.base_quantity !== l.quantity ? (
                      <span className="block text-xs text-muted">
                        {formatQuantity(l.base_quantity)} base
                      </span>
                    ) : null}
                  </Td>
                  {o.fulfilment_method === "delivery" ? (
                    <>
                      <Td>{formatQuantity(l.picked_quantity)}</Td>
                      <Td>{formatQuantity(l.delivered_quantity)}</Td>
                    </>
                  ) : null}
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
              <Table
                head={[
                  "Provider",
                  "Reference",
                  "Status",
                  "Amount",
                  "Refunded",
                  "Pays this order",
                  "Started",
                ]}
              >
                {o.payments.map((p) => (
                  <tr key={p.id}>
                    <Td>{p.provider}</Td>
                    <Td className="font-mono text-xs">
                      {p.provider_reference}
                    </Td>
                    <Td>
                      <StatusBadge status={p.status} label={p.status} />
                      {p.failure_reason ? (
                        <span className="block text-xs text-muted">
                          {p.failure_reason}
                        </span>
                      ) : null}
                    </Td>
                    <Td>{formatPrice(p.amount)}</Td>
                    <Td>{formatPrice(p.refunded_amount)}</Td>
                    <Td>{p.applied_to_order ? "Yes" : "No"}</Td>
                    <Td className="whitespace-nowrap text-xs">
                      {formatDateTime(p.created_at)}
                    </Td>
                  </tr>
                ))}
              </Table>
            )}
          </Card>
          {o.refunds.length > 0 ? (
            <Card title="Refunds">
              <Table
                head={[
                  "Status",
                  "Amount",
                  "Reason",
                  "Requested by",
                  "Requested",
                  "Completed",
                ]}
              >
                {o.refunds.map((r) => (
                  <tr key={r.id}>
                    <Td>
                      <StatusBadge status={r.status} label={r.status} />
                      {r.failure_reason ? (
                        <span className="block text-xs text-muted">
                          {r.failure_reason}
                        </span>
                      ) : null}
                    </Td>
                    <Td>{formatPrice(r.amount)}</Td>
                    <Td>{r.reason}</Td>
                    <Td>{r.requested_by}</Td>
                    <Td className="whitespace-nowrap text-xs">
                      {formatDateTime(r.created_at)}
                    </Td>
                    <Td className="whitespace-nowrap text-xs">
                      {formatDateTime(r.completed_at)}
                    </Td>
                  </tr>
                ))}
              </Table>
            </Card>
          ) : null}
          {o.pick_lists.length > 0 || o.deliveries.length > 0 ? (
            <Card title="Picking and delivery">
              <ul className="space-y-2 text-sm">
                {o.pick_lists.map((p) => (
                  <li key={p.id} className="flex flex-wrap items-center gap-2">
                    <Link
                      className="font-mono text-xs text-blue hover:underline"
                      href={`/erp/pick-lists/${p.id}`}
                    >
                      {p.number}
                    </Link>
                    <StatusBadge status={p.status} label={p.status_label} />
                    <span className="text-xs text-muted">
                      {formatDateTime(p.picked_at ?? p.created_at)}
                    </span>
                  </li>
                ))}
                {o.deliveries.map((d) => (
                  <li key={d.id} className="flex flex-wrap items-center gap-2">
                    <Link
                      className="font-mono text-xs text-blue hover:underline"
                      href={`/erp/deliveries/${d.id}`}
                    >
                      {d.number}
                    </Link>
                    <StatusBadge status={d.status} label={d.status_label} />
                    <span className="text-xs text-muted">
                      {d.scheduled_date ?? "not scheduled"}
                      {d.driver ? ` · ${d.driver}` : ""}
                      {d.vehicle ? ` · ${d.vehicle}` : ""}
                    </span>
                  </li>
                ))}
              </ul>
            </Card>
          ) : null}
          {["paid", "refund_pending", "refunded"].includes(o.payment_status) ? (
            <OrderReturns
              orderId={o.id}
              canAsk={
                can("sales.create") &&
                ["fulfilled", "partially_fulfilled"].includes(
                  o.fulfilment_status,
                )
              }
            />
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
                      {n.error ? (
                        <span className="block text-xs text-danger">
                          {n.error}
                        </span>
                      ) : null}
                    </Td>
                  </tr>
                ))}
              </Table>
            </Card>
          ) : null}
        </div>
        <Card title="Actions">
          <div className="space-y-3">
            {act.error || start.error ? (
              <ErrorNotice error={act.error ?? start.error} />
            ) : null}
            {mode === "refund" ? (
              <ReasonForm
                label="Reason for the refund"
                button={`Refund ${o.currency} ${formatPrice(o.paid_total)}`}
                danger
                pending={act.isPending}
                onCancel={() => setMode(null)}
                onSubmit={(reason) =>
                  act.mutate({
                    path: "refund",
                    body: { reason, idempotency_key: refundKey.current },
                  })
                }
              />
            ) : mode === "cancel" ? (
              <ReasonForm
                label="Reason for cancelling"
                button="Cancel order"
                danger
                pending={act.isPending}
                onCancel={() => setMode(null)}
                onSubmit={(reason) =>
                  act.mutate({ path: "cancel", body: { reason } })
                }
              />
            ) : (
              <div className="flex flex-col gap-2">
                {allowed.ready && can("orders.fulfil") ? (
                  <Button
                    disabled={act.isPending}
                    onClick={() => act.mutate({ path: "ready" })}
                  >
                    Mark ready for pickup
                  </Button>
                ) : null}
                {allowed.handOver && can("orders.fulfil") ? (
                  <Button
                    disabled={act.isPending}
                    onClick={() => act.mutate({ path: "hand-over" })}
                  >
                    Hand over to customer
                  </Button>
                ) : null}
                {allowed.pick && canDelivery("deliveries.pick") ? (
                  <Button
                    disabled={start.isPending}
                    onClick={() => start.mutate("pick")}
                  >
                    Create pick list
                  </Button>
                ) : null}
                {allowed.plan && canDelivery("deliveries.dispatch") ? (
                  <Button
                    disabled={start.isPending}
                    onClick={() => start.mutate("plan")}
                  >
                    Plan delivery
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
                {!Object.values(allowed).some(Boolean) ? (
                  <p className="text-sm text-muted">
                    Nothing to do for this order.
                  </p>
                ) : null}
                {o.fulfilment_method === "delivery" &&
                o.status === "confirmed" ? (
                  <p className="text-xs text-muted">
                    The stock stays reserved for this order until it is
                    delivered.
                  </p>
                ) : null}
              </div>
            )}
          </div>
        </Card>
      </div>
    </>
  );
}
