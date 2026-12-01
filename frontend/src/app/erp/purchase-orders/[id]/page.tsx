"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useParams } from "next/navigation";
import { useState } from "react";

import { BackLink, Facts, StatusBadge } from "@/components/inventory/parts";
import { Badge, Button, Card, EmptyState, ErrorNotice, Field, Input, Loading, PageHeader, Select, Table, Td } from "@/components/ui";
import { api, type Paginated } from "@/lib/api";
import { formatPrice, formatQuantity, isDecimal } from "@/lib/decimal";
import { splitSerials, useLocations, useWarehouses, type GoodsReceipt, type PurchaseOrder, type SupplierInvoice } from "@/lib/inventory";
import { canAnywhere, canInWarehouse, formatDateTime } from "@/lib/permissions";
import { useMe } from "@/lib/session";

export default function PurchaseOrderPage() {
  const { id } = useParams<{ id: string }>();
  const { data: me } = useMe();
  const client = useQueryClient();
  const warehouses = useWarehouses();
  const order = useQuery({ queryKey: ["purchase-orders", id], queryFn: () => api<PurchaseOrder>(`/purchase-orders/${id}/`) });
  const refresh = (o?: PurchaseOrder) => {
    if (o) client.setQueryData(["purchase-orders", id], o);
    client.invalidateQueries({ queryKey: ["purchase-orders"] });
    client.invalidateQueries({ queryKey: ["goods-receipts", id] });
    client.invalidateQueries({ queryKey: ["supplier-invoices", id] });
  };
  const step = useMutation({
    mutationFn: (name: string) => api<PurchaseOrder>(`/purchase-orders/${id}/${name}/`, { method: "POST" }),
    onSuccess: refresh,
  });
  if (order.isPending) return <Loading />;
  if (order.error) return <ErrorNotice error={order.error} />;
  const o = order.data;
  const warehouse = (warehouses.data ?? []).find((w) => w.id === o.warehouse);
  const can = (code: string) => canInWarehouse(me, code, warehouse);
  const actions: [string, string, boolean][] = [
    ["submit", "Submit", o.status === "draft" && can("purchasing.create")],
    ["approve", "Approve", o.status === "pending_approval" && can("purchasing.approve")],
    ["reject", "Send back to draft", o.status === "pending_approval" && can("purchasing.approve")],
    ["close", "Close short", ["approved", "partially_received"].includes(o.status) && o.lines.some((l) => Number(l.received_quantity) > 0) && can("purchasing.approve")],
    ["cancel", "Cancel order", ["draft", "pending_approval", "approved"].includes(o.status) && o.lines.every((l) => Number(l.received_quantity) === 0) && can("purchasing.create")],
  ];
  const showPrices = o.total !== undefined;
  const receivable = ["approved", "partially_received"].includes(o.status) && can("purchasing.receive");
  const invoiceable = !["draft", "pending_approval", "cancelled"].includes(o.status) && can("purchasing.invoice");
  return (
    <>
      <BackLink href="/erp/purchase-orders">Purchase orders</BackLink>
      <PageHeader
        title={`Purchase order ${o.number}`}
        description={`${o.supplier_code} · ${o.supplier_name} → ${o.warehouse_code}${o.note ? ` · ${o.note}` : ""}`}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge status={o.status} label={o.status_label} main />
            {actions
              .filter(([, , show]) => show)
              .map(([name, label]) => (
                <Button key={name} variant={["cancel", "reject", "close"].includes(name) ? "secondary" : "primary"} disabled={step.isPending} onClick={() => step.mutate(name)}>
                  {label}
                </Button>
              ))}
          </div>
        }
      />
      <ErrorNotice error={step.error} />
      <Facts
        items={[
          ["Total", showPrices ? <span data-testid="po-total">{`${formatPrice(o.total)} ${o.currency}`}</span> : "Hidden"],
          ["Approved", o.auto_approved ? "Within the approval limit" : o.approved_by_name ? `${o.approved_by_name}, ${formatDateTime(o.approved_at)}` : null],
          ["Expected", o.expected_date],
          ["Raised by", o.created_by_name],
        ]}
      />
      <Card title="Lines">
        <Table
          head={[
            "SKU",
            "Item",
            "Ordered",
            ...(showPrices ? ["Unit price", "Discount", "Line total"] : []),
            "Received",
            "Rejected",
            "Outstanding",
          ]}
        >
          {o.lines.map((l) => (
            <tr key={l.id}>
              <Td className="font-mono text-xs">{l.sku}</Td>
              <Td>
                {l.item_name}
                {l.order_unit_code !== l.unit ? (
                  <span className="block text-xs text-muted">
                    1 {l.order_unit_code} = {formatQuantity(l.factor)} {l.unit}
                  </span>
                ) : null}
              </Td>
              <Td>
                {formatQuantity(l.quantity)} {l.order_unit_code}
              </Td>
              {showPrices ? (
                <>
                  <Td>{formatPrice(l.unit_price)}</Td>
                  <Td>{Number(l.discount_percent) ? `${formatQuantity(l.discount_percent)} %` : "—"}</Td>
                  <Td>{formatPrice(l.line_total)}</Td>
                </>
              ) : null}
              <Td>{formatQuantity(l.received_quantity)}</Td>
              <Td>{formatQuantity(l.rejected_quantity)}</Td>
              <Td className={Number(l.outstanding_quantity) > 0 ? "font-medium" : ""}>{formatQuantity(l.outstanding_quantity)}</Td>
            </tr>
          ))}
        </Table>
      </Card>
      {receivable ? <Receive order={o} onDone={refresh} /> : null}
      <Receipts orderId={o.id} />
      {canAnywhere(me, "purchasing.view") ? <Invoices order={o} canRecord={invoiceable} /> : null}
    </>
  );
}

type ReceiptDraft = { quantity: string; rejected: string; reason: string; lot: string; serials: string };

function Receive({ order, onDone }: { order: PurchaseOrder; onDone: (o: PurchaseOrder) => void }) {
  const locations = useLocations(order.warehouse);
  const open = order.lines.filter((l) => Number(l.outstanding_quantity) > 0);
  const [drafts, setDrafts] = useState<Record<string, ReceiptDraft>>({});
  const [freight, setFreight] = useState("");
  const [deliveryNote, setDeliveryNote] = useState("");
  const [location, setLocation] = useState("");
  const draft = (id: string): ReceiptDraft => drafts[id] ?? { quantity: "", rejected: "", reason: "", lot: "", serials: "" };
  const set = (id: string, patch: Partial<ReceiptDraft>) => setDrafts((d) => ({ ...d, [id]: { ...draft(id), ...patch } }));
  const entered = open.filter((l) => draft(l.id).quantity || draft(l.id).rejected);
  const valid =
    entered.length > 0 &&
    entered.every((l) => {
      const d = draft(l.id);
      return (!d.quantity || isDecimal(d.quantity)) && (!d.rejected || (isDecimal(d.rejected) && d.reason.trim()));
    }) &&
    (!freight || isDecimal(freight));
  const receive = useMutation({
    mutationFn: () =>
      api<PurchaseOrder>(`/purchase-orders/${order.id}/receive/`, {
        method: "POST",
        body: {
          location: location || null,
          freight: freight || "0",
          delivery_note: deliveryNote,
          lines: entered.map((l) => {
            const d = draft(l.id);
            return {
              line: l.id,
              quantity: d.quantity || "0",
              rejected_quantity: d.rejected || "0",
              rejection_reason: d.reason,
              lot_number: d.lot,
              serials: splitSerials(d.serials),
            };
          }),
        },
      }),
    onSuccess: (o) => {
      setDrafts({});
      setFreight("");
      setDeliveryNote("");
      onDone(o);
    },
  });
  return (
    <div className="mt-6">
      <Card title="Receive a delivery">
        <p className="mb-3 text-sm text-muted">
          Enter what arrived in the order unit. Rejected goods do not enter stock. Freight is shared across the accepted lines by value and added to their cost.
        </p>
        <div className="mb-3 grid gap-3 sm:grid-cols-3">
          <Field label="Into location" htmlFor="grn-location">
            <Select id="grn-location" value={location} onChange={(e) => setLocation(e.target.value)}>
              <option value="">Default (MAIN)</option>
              {(locations.data ?? []).map((l) => (
                <option key={l.id} value={l.id}>
                  {l.code}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Supplier delivery note" htmlFor="grn-dn">
            <Input id="grn-dn" value={deliveryNote} onChange={(e) => setDeliveryNote(e.target.value)} />
          </Field>
          <Field label="Freight and charges (QAR)" htmlFor="grn-freight">
            <Input id="grn-freight" inputMode="decimal" value={freight} onChange={(e) => setFreight(e.target.value)} />
          </Field>
        </div>
        <Table head={["SKU", "Outstanding", "Accepted", "Rejected", "Reason", "Lot / serials"]}>
          {open.map((l) => (
            <tr key={l.id}>
              <Td className="font-mono text-xs">{l.sku}</Td>
              <Td>
                {formatQuantity(l.outstanding_quantity)} {l.order_unit_code}
              </Td>
              <Td>
                <Input aria-label={`Accepted quantity for ${l.sku}`} inputMode="decimal" className="w-24" value={draft(l.id).quantity} onChange={(e) => set(l.id, { quantity: e.target.value })} />
              </Td>
              <Td>
                <Input aria-label={`Rejected quantity for ${l.sku}`} inputMode="decimal" className="w-24" value={draft(l.id).rejected} onChange={(e) => set(l.id, { rejected: e.target.value })} />
              </Td>
              <Td>
                <Input aria-label={`Rejection reason for ${l.sku}`} value={draft(l.id).reason} onChange={(e) => set(l.id, { reason: e.target.value })} />
              </Td>
              <Td>
                {l.tracking === "lot" ? (
                  <Input aria-label={`Lot number for ${l.sku}`} placeholder="Lot" value={draft(l.id).lot} onChange={(e) => set(l.id, { lot: e.target.value })} />
                ) : l.tracking === "serial" ? (
                  <Input aria-label={`Serial numbers for ${l.sku}`} placeholder="Serial numbers" value={draft(l.id).serials} onChange={(e) => set(l.id, { serials: e.target.value })} />
                ) : (
                  <span className="text-xs text-muted">—</span>
                )}
              </Td>
            </tr>
          ))}
        </Table>
        <div className="mt-4">
          <Button disabled={!valid || receive.isPending} onClick={() => receive.mutate()}>
            Record receipt
          </Button>
        </div>
        <div className="mt-2">
          <ErrorNotice error={receive.error} />
        </div>
      </Card>
    </div>
  );
}

function Receipts({ orderId }: { orderId: string }) {
  const receipts = useQuery({
    queryKey: ["goods-receipts", orderId],
    queryFn: () => api<Paginated<GoodsReceipt>>("/goods-receipts/", { params: { purchase_order: orderId } }),
  });
  return (
    <div className="mt-6">
      <Card title="Goods receipts">
        {receipts.isPending ? (
          <Loading />
        ) : receipts.error ? (
          <ErrorNotice error={receipts.error} />
        ) : receipts.data.results.length === 0 ? (
          <EmptyState>Nothing received yet.</EmptyState>
        ) : (
          <div className="space-y-4">
            {receipts.data.results.map((r) => (
              <div key={r.id}>
                <p className="mb-1 text-sm">
                  <span className="font-mono font-medium">{r.number}</span> · {formatDateTime(r.received_at)} · {r.received_by_name}
                  {r.delivery_note ? ` · DN ${r.delivery_note}` : ""}
                  {r.freight !== undefined && Number(r.freight) > 0 ? ` · freight ${formatPrice(r.freight)} QAR` : ""} · into {r.location_code}
                </p>
                <Table head={["SKU", "Accepted", "Rejected", "Stock added", ...(r.lines[0]?.landed_unit_cost !== undefined ? ["Landed cost / unit"] : [])]}>
                  {r.lines.map((l) => (
                    <tr key={l.id}>
                      <Td className="font-mono text-xs">{l.sku}</Td>
                      <Td>
                        {formatQuantity(l.quantity)} {l.order_unit_code}
                        {l.lot_number ? <span className="block text-xs text-muted">Lot {l.lot_number}</span> : null}
                      </Td>
                      <Td>
                        {Number(l.rejected_quantity) ? `${formatQuantity(l.rejected_quantity)} · ${l.rejection_reason}` : "—"}
                      </Td>
                      <Td>
                        {formatQuantity(l.base_quantity)} {l.unit}
                      </Td>
                      {l.landed_unit_cost !== undefined ? <Td>{formatPrice(l.landed_unit_cost)}</Td> : null}
                    </tr>
                  ))}
                </Table>
              </div>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}

function Invoices({ order, canRecord }: { order: PurchaseOrder; canRecord: boolean }) {
  const client = useQueryClient();
  const invoices = useQuery({
    queryKey: ["supplier-invoices", order.id],
    queryFn: () => api<Paginated<SupplierInvoice>>("/supplier-invoices/", { params: { purchase_order: order.id } }),
  });
  const [number, setNumber] = useState("");
  const [date, setDate] = useState("");
  const [lines, setLines] = useState<Record<string, { quantity: string; price: string }>>({});
  const priced = order.lines.filter((l) => Number(l.received_quantity) > 0);
  const entry = (id: string) => lines[id] ?? { quantity: "", price: "" };
  const filled = priced.filter((l) => entry(l.id).quantity);
  const record = useMutation({
    mutationFn: () =>
      api<SupplierInvoice>("/supplier-invoices/", {
        method: "POST",
        body: {
          purchase_order: order.id,
          supplier_invoice_number: number,
          invoice_date: date,
          lines: filled.map((l) => ({ line: l.id, quantity: entry(l.id).quantity, unit_price: entry(l.id).price || l.net_unit_price })),
        },
      }),
    onSuccess: () => {
      setNumber("");
      setLines({});
      client.invalidateQueries({ queryKey: ["supplier-invoices"] });
    },
  });
  return (
    <div className="mt-6">
      <Card title="Supplier invoices">
        <p className="mb-3 text-sm text-muted">
          Each invoice is matched against the order and what was received: billed quantities may not exceed received quantities, and prices must be within the tolerance.
        </p>
        {invoices.isPending ? (
          <Loading />
        ) : invoices.error ? (
          <ErrorNotice error={invoices.error} />
        ) : invoices.data.results.length === 0 ? (
          <EmptyState>No invoices recorded.</EmptyState>
        ) : (
          <Table head={["Number", "Supplier invoice", "Date", "Total", "Match"]}>
            {invoices.data.results.map((inv) => (
              <tr key={inv.id}>
                <Td className="font-mono text-xs">{inv.number}</Td>
                <Td>{inv.supplier_invoice_number}</Td>
                <Td>{inv.invoice_date}</Td>
                <Td>
                  {formatPrice(inv.total)} {inv.currency}
                </Td>
                <Td>
                  <StatusBadge status={inv.status} label={inv.status_label} />
                  {inv.mismatches.map((m) => (
                    <span key={`${m.sku}-${m.kind}`} className="block text-xs text-danger">
                      {m.sku}: {m.message}
                    </span>
                  ))}
                </Td>
              </tr>
            ))}
          </Table>
        )}
        {canRecord && priced.length ? (
          <div className="mt-4 space-y-3 rounded-md border border-dashed border-border p-3">
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Supplier invoice number" htmlFor="inv-number">
                <Input id="inv-number" value={number} onChange={(e) => setNumber(e.target.value)} />
              </Field>
              <Field label="Invoice date" htmlFor="inv-date">
                <Input id="inv-date" type="date" value={date} onChange={(e) => setDate(e.target.value)} />
              </Field>
            </div>
            <Table head={["SKU", "Received", "Billed quantity", `Billed unit price (${order.currency})`]}>
              {priced.map((l) => (
                <tr key={l.id}>
                  <Td className="font-mono text-xs">{l.sku}</Td>
                  <Td>
                    {formatQuantity(l.received_quantity)} {l.order_unit_code}
                  </Td>
                  <Td>
                    <Input
                      aria-label={`Billed quantity for ${l.sku}`}
                      inputMode="decimal"
                      className="w-24"
                      value={entry(l.id).quantity}
                      onChange={(e) => setLines((s) => ({ ...s, [l.id]: { ...entry(l.id), quantity: e.target.value } }))}
                    />
                  </Td>
                  <Td>
                    <Input
                      aria-label={`Billed unit price for ${l.sku}`}
                      inputMode="decimal"
                      className="w-28"
                      placeholder={l.net_unit_price ? formatPrice(l.net_unit_price) : ""}
                      value={entry(l.id).price}
                      onChange={(e) => setLines((s) => ({ ...s, [l.id]: { ...entry(l.id), price: e.target.value } }))}
                    />
                  </Td>
                </tr>
              ))}
            </Table>
            <Button
              disabled={!number.trim() || !date || !filled.length || filled.some((l) => !isDecimal(entry(l.id).quantity) || (entry(l.id).price !== "" && !isDecimal(entry(l.id).price))) || record.isPending}
              onClick={() => record.mutate()}
            >
              Record invoice
            </Button>
            <ErrorNotice error={record.error} />
          </div>
        ) : canRecord ? (
          <p className="mt-3 text-sm text-muted">
            <Badge>Note</Badge> Invoices can be recorded once goods are received.
          </p>
        ) : null}
      </Card>
    </div>
  );
}
