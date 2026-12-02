"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";

import { BackLink, Facts, StatusBadge } from "@/components/inventory/parts";
import { CreditFigures, LinesTable, Totals } from "@/components/orders/parts";
import { Button, Card, EmptyState, ErrorNotice, Field, Input, Loading, PageHeader, Table, Td } from "@/components/ui";
import { api } from "@/lib/api";
import { formatPrice, formatQuantity, isDecimal } from "@/lib/decimal";
import { creditRefusal, invoiceBody, type CreditCheck, type SalesInvoice, type SalesOrder } from "@/lib/orders";
import { canInBranch, formatDateTime } from "@/lib/permissions";
import { useMe } from "@/lib/session";

export default function SalesOrderPage() {
  const { id } = useParams<{ id: string }>();
  const { data: me } = useMe();
  const client = useQueryClient();
  const order = useQuery({ queryKey: ["sales-orders", id], queryFn: () => api<SalesOrder>(`/sales-orders/${id}/`) });
  const draft = order.data?.status === "draft";
  const check = useQuery({
    queryKey: ["sales-orders", id, "credit-check"],
    queryFn: () => api<CreditCheck>(`/sales-orders/${id}/credit-check/`),
    enabled: draft,
  });
  const [override, setOverride] = useState("");
  const [cancelling, setCancelling] = useState(false);
  const [reason, setReason] = useState("");
  const refresh = (o?: SalesOrder) => {
    if (o) client.setQueryData(["sales-orders", id], o);
    client.invalidateQueries({ queryKey: ["sales-orders"] });
  };
  const confirm = useMutation({
    mutationFn: (overrideReason: string) => api<SalesOrder>(`/sales-orders/${id}/confirm/`, { method: "POST", body: overrideReason ? { override_reason: overrideReason } : {} }),
    onSuccess: (o) => {
      setOverride("");
      refresh(o);
    },
  });
  const cancel = useMutation({
    mutationFn: () => api<SalesOrder>(`/sales-orders/${id}/cancel/`, { method: "POST", body: { reason } }),
    onSuccess: (o) => {
      setCancelling(false);
      refresh(o);
    },
  });
  if (order.isPending) return <Loading />;
  if (order.error) return <ErrorNotice error={order.error} />;
  const o = order.data;
  const can = (code: string) => canInBranch(me, code, o.branch);
  const refused = creditRefusal(confirm.error);
  const canOverride = can("customers.credit_override");
  const invoiceable = ["confirmed", "partly_invoiced"].includes(o.status) && can("orders.fulfil");

  return (
    <>
      <BackLink href="/erp/sales-orders">Sales orders</BackLink>
      <PageHeader
        title={`Sales order ${o.number}`}
        description={`${o.customer_code} · ${o.customer_name}${o.project_name ? ` · ${o.project_name}` : ""} · ${o.branch_code} from ${o.warehouse_code}`}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge status={o.status} label={o.status_label} main />
            {draft && can("sales.create") ? (
              <Button disabled={confirm.isPending} onClick={() => confirm.mutate("")}>
                Confirm order
              </Button>
            ) : null}
            {["draft", "confirmed"].includes(o.status) && can("sales.cancel") && !cancelling ? (
              <Button variant="secondary" onClick={() => setCancelling(true)}>
                Cancel order
              </Button>
            ) : null}
          </div>
        }
      />
      {refused ? (
        <div className="mb-4">
          <Card title={refused.code === "credit_hold" ? "Customer is on credit hold" : "Over the credit limit"}>
            <p className="mb-3 text-sm" role="alert">
              {refused.message}
            </p>
            {refused.credit ? <CreditFigures credit={refused.credit} /> : null}
            {canOverride ? (
              <form
                className="mt-4 flex flex-wrap items-end gap-2"
                onSubmit={(e) => {
                  e.preventDefault();
                  if (override.trim()) confirm.mutate(override.trim());
                }}
              >
                <div className="min-w-64 flex-1">
                  <Field label="Reason to go over credit" htmlFor="override-reason" hint="Recorded with your name in the audit log">
                    <Input id="override-reason" value={override} onChange={(e) => setOverride(e.target.value)} />
                  </Field>
                </div>
                <Button type="submit" disabled={!override.trim() || confirm.isPending}>
                  Confirm with override
                </Button>
              </form>
            ) : (
              <p className="mt-3 text-sm text-muted">A branch manager can confirm it with a reason, or take a payment first.</p>
            )}
          </Card>
        </div>
      ) : (
        <ErrorNotice error={confirm.error} />
      )}
      {cancelling ? (
        <div className="mb-4">
          <Card>
            <form
              className="flex flex-wrap items-end gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                if (reason.trim()) cancel.mutate();
              }}
            >
              <div className="min-w-64 flex-1">
                <Field label="Why is it cancelled?" htmlFor="cancel-reason">
                  <Input id="cancel-reason" value={reason} onChange={(e) => setReason(e.target.value)} />
                </Field>
              </div>
              <Button type="submit" disabled={!reason.trim() || cancel.isPending}>
                Cancel order
              </Button>
              <Button type="button" variant="secondary" onClick={() => setCancelling(false)}>
                Back
              </Button>
            </form>
            <ErrorNotice error={cancel.error} />
          </Card>
        </div>
      ) : null}
      {draft && check.data && !refused ? (
        <div className="mb-4">
          <Card title="Credit before confirming">
            <CreditFigures credit={check.data} />
            <p className="mt-2 text-sm text-muted">
              This order: {formatPrice(check.data.order_amount)}. Exposure after confirming: {formatPrice(check.data.exposure_after)}
              {check.data.within_limit ? "." : ", which needs a manager's override."}
            </p>
          </Card>
        </div>
      ) : null}
      <Facts
        items={[
          ["Payment terms", `${o.payment_terms_days} days`],
          [
            "Quotation",
            o.quotation ? (
              <Link className="text-blue hover:underline" href={`/erp/quotations/${o.quotation}`}>
                {o.quotation_number}
              </Link>
            ) : null,
          ],
          ["Contact", o.contact_name || null],
          ["Deliver to", o.address_text || null],
          ["Customer reference", o.customer_reference || null],
          ["Confirmed", o.confirmed_by_name ? `${o.confirmed_by_name}, ${formatDateTime(o.confirmed_at)}` : null],
          ["Credit override", o.credit_override_reason || null],
          ["Invoiced", `${formatPrice(o.invoiced_total)} of ${formatPrice(o.total)}`],
        ]}
      />
      {o.cancelled_reason ? <p className="mb-4 text-sm text-danger">Cancelled: {o.cancelled_reason}</p> : null}
      <Card title="Lines">
        <LinesTable
          lines={o.lines}
          currency={o.currency}
          extra={[{ head: "Invoiced", cell: (l) => formatQuantity(l.invoiced_quantity) }]}
        />
        <Totals doc={o} />
      </Card>
      {invoiceable ? <Invoice key={o.invoiced_total} order={o} onDone={() => refresh()} /> : null}
      <div className="mt-6">
        <Card title="Invoices">
          {o.invoices.length === 0 ? (
            <EmptyState>No invoices yet.</EmptyState>
          ) : (
            <Table head={["Invoice", "Date", "Due", "Total"]}>
              {o.invoices.map((i) => (
                <tr key={i.id}>
                  <Td className="font-mono text-xs">
                    <Link className="text-blue hover:underline" href={`/erp/sales-invoices/${i.id}`}>
                      {i.number}
                    </Link>
                  </Td>
                  <Td>{i.date}</Td>
                  <Td>{i.due_date}</Td>
                  <Td>{formatPrice(i.total)}</Td>
                </tr>
              ))}
            </Table>
          )}
        </Card>
      </div>
    </>
  );
}

function Invoice({ order, onDone }: { order: SalesOrder; onDone: () => void }) {
  const open = order.lines.filter((l) => Number(l.remaining_quantity) > 0);
  const [quantities, setQuantities] = useState<Record<string, string>>(() => Object.fromEntries(open.map((l) => [l.id, formatQuantity(l.remaining_quantity)])));
  const [date, setDate] = useState("");
  const invoice = useMutation({
    mutationFn: () => api<SalesInvoice>(`/sales-orders/${order.id}/invoice/`, { method: "POST", body: invoiceBody(order.lines, quantities, date) }),
    onSuccess: () => {
      setQuantities({});
      onDone();
    },
  });
  const valid = open.some((l) => Number(quantities[l.id] || 0) > 0) && open.every((l) => !quantities[l.id] || isDecimal(quantities[l.id]));
  return (
    <div className="mt-6">
      <Card title="Invoice and deliver">
        <p className="mb-3 text-sm text-muted">Issues the stock reserved for the order and posts the invoice to the customer&apos;s account. Leave the quantities as they are to invoice everything remaining.</p>
        <Table head={["Item", "Remaining", "Invoice now"]}>
          {open.map((l) => (
            <tr key={l.id}>
              <Td>
                {l.description}
                <span className="block font-mono text-xs text-muted">{l.sku}</span>
              </Td>
              <Td>
                {formatQuantity(l.remaining_quantity)} {l.unit_code}
              </Td>
              <Td>
                <Input
                  aria-label={`Invoice quantity for ${l.sku}`}
                  inputMode="decimal"
                  className="max-w-32"
                  value={quantities[l.id] ?? ""}
                  onChange={(e) => setQuantities((q) => ({ ...q, [l.id]: e.target.value }))}
                />
              </Td>
            </tr>
          ))}
        </Table>
        <div className="mt-4 flex flex-wrap items-end gap-2">
          <Field label="Invoice date" htmlFor="invoice-date" hint="Empty: today">
            <Input id="invoice-date" type="date" value={date} onChange={(e) => setDate(e.target.value)} />
          </Field>
          <Button disabled={!valid || invoice.isPending} onClick={() => invoice.mutate()}>
            Create invoice
          </Button>
        </div>
        <div className="mt-2">
          <ErrorNotice error={invoice.error} />
        </div>
      </Card>
    </div>
  );
}
