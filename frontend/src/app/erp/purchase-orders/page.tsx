"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { ItemPicker, type PickedItem } from "@/components/catalog/item-picker";
import { DocumentList } from "@/components/inventory/document-list";
import { WarehouseSelect } from "@/components/inventory/parts";
import { Button, Card, ErrorNotice, Field, Input, PageHeader, Select, Table, Td } from "@/components/ui";
import { api } from "@/lib/api";
import { formatPrice, formatQuantity, isDecimal } from "@/lib/decimal";
import { useSuppliers, useWarehouses, type PurchaseOrder } from "@/lib/inventory";
import { canAnywhere, canInWarehouse } from "@/lib/permissions";
import { useMe } from "@/lib/session";

const STATUSES: [string, string][] = [
  ["draft", "Draft"],
  ["pending_approval", "Waiting for approval"],
  ["approved", "Approved"],
  ["partially_received", "Partially received"],
  ["received", "Received"],
  ["closed", "Closed short"],
  ["cancelled", "Cancelled"],
];

export default function PurchaseOrdersPage() {
  const { data: me } = useMe();
  const [creating, setCreating] = useState(false);
  return (
    <>
      <PageHeader
        title="Purchase orders"
        description="Orders within the approval limit are approved when submitted; larger ones wait for a second person. Receive deliveries against the order."
        actions={canAnywhere(me, "purchasing.create") && !creating ? <Button onClick={() => setCreating(true)}>New purchase order</Button> : null}
      />
      {creating ? <NewOrder onCancel={() => setCreating(false)} /> : null}
      <DocumentList<PurchaseOrder>
        path="/purchase-orders/"
        queryKey="purchase-orders"
        basePath="/erp/purchase-orders"
        statuses={STATUSES}
        empty="No purchase orders yet."
        columns={[
          { head: "Supplier", cell: (o) => o.supplier_name },
          { head: "Warehouse", cell: (o) => <span className="font-mono text-xs">{o.warehouse_code}</span> },
          { head: "Total", cell: (o) => (o.total ? `${formatPrice(o.total)} ${o.currency}` : "—") },
        ]}
      />
    </>
  );
}

type Draft = { key: number; item: PickedItem; unit: string; unitCode: string; quantity: string; price: string; discount: string };
let nextKey = 1;

function NewOrder({ onCancel }: { onCancel: () => void }) {
  const { data: me } = useMe();
  const router = useRouter();
  const client = useQueryClient();
  const suppliers = useSuppliers();
  const warehouses = useWarehouses();
  const [supplier, setSupplier] = useState("");
  const [warehouse, setWarehouse] = useState("");
  const [expected, setExpected] = useState("");
  const [reference, setReference] = useState("");
  const [lines, setLines] = useState<Draft[]>([]);
  const [item, setItem] = useState<PickedItem | null>(null);
  const [pickerKey, setPickerKey] = useState(0);
  const [unit, setUnit] = useState("");
  const [quantity, setQuantity] = useState("");
  const [price, setPrice] = useState("");
  const [discount, setDiscount] = useState("");
  const units = item
    ? [
        { id: item.product.base_unit, code: item.product.base_unit_code, factor: "1" },
        ...item.product.conversions.filter((c) => c.is_active && c.can_purchase).map((c) => ({ id: c.unit, code: c.unit_code, factor: c.factor })),
      ]
    : [];
  const create = useMutation({
    mutationFn: (submit: boolean) =>
      api<PurchaseOrder>("/purchase-orders/", {
        method: "POST",
        body: {
          supplier,
          warehouse,
          submit,
          expected_date: expected || null,
          supplier_reference: reference,
          lines: lines.map((l) => ({ variant: l.item.variant.id, unit: l.unit, quantity: l.quantity, unit_price: l.price, discount_percent: l.discount || "0" })),
        },
      }),
    onSuccess: (o) => {
      client.invalidateQueries({ queryKey: ["purchase-orders"] });
      router.push(`/erp/purchase-orders/${o.id}`);
    },
  });
  const allowed = (id: string) => canInWarehouse(me, "purchasing.create", (warehouses.data ?? []).find((w) => w.id === id));
  const canAdd = item && unit && isDecimal(quantity) && Number(quantity) > 0 && isDecimal(price) && (!discount || isDecimal(discount, 2));
  const supplierCurrency = suppliers.data?.find((s) => s.id === supplier)?.currency ?? "QAR";

  return (
    <div className="mb-6">
      <Card title="New purchase order">
        <div className="mb-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <Field label="Supplier" htmlFor="po-supplier">
            <Select id="po-supplier" value={supplier} onChange={(e) => setSupplier(e.target.value)}>
              <option value="">Choose…</option>
              {(suppliers.data ?? []).map((s) => (
                <option key={s.id} value={s.id}>
                  {s.code} · {s.name}
                </option>
              ))}
            </Select>
          </Field>
          <WarehouseSelect id="po-warehouse" label="Deliver to" value={warehouse} onChange={setWarehouse} only={allowed} />
          <Field label="Expected delivery" htmlFor="po-expected">
            <Input id="po-expected" type="date" value={expected} onChange={(e) => setExpected(e.target.value)} />
          </Field>
          <Field label="Supplier reference" htmlFor="po-reference">
            <Input id="po-reference" value={reference} onChange={(e) => setReference(e.target.value)} />
          </Field>
        </div>
        {lines.length ? (
          <Table head={["SKU", "Item", "Quantity", `Unit price (${supplierCurrency})`, "Discount", ""]}>
            {lines.map((l) => (
              <tr key={l.key}>
                <Td className="font-mono text-xs">{l.item.variant.sku}</Td>
                <Td>{l.item.variant.display_name}</Td>
                <Td>
                  {formatQuantity(l.quantity)} {l.unitCode}
                </Td>
                <Td>{formatPrice(l.price)}</Td>
                <Td>{l.discount ? `${l.discount} %` : "—"}</Td>
                <Td className="text-right">
                  <Button variant="ghost" onClick={() => setLines(lines.filter((x) => x.key !== l.key))} aria-label={`Remove ${l.item.variant.sku}`}>
                    Remove
                  </Button>
                </Td>
              </tr>
            ))}
          </Table>
        ) : null}
        <div className="mt-3 grid gap-3 rounded-md border border-dashed border-border p-3 lg:grid-cols-2">
          <ItemPicker key={pickerKey} id="po-item" onPick={(p) => { setItem(p); setUnit(p?.product.base_unit ?? ""); }} />
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Order unit" htmlFor="po-unit">
              <Select id="po-unit" value={unit} onChange={(e) => setUnit(e.target.value)} disabled={!item}>
                {units.map((u) => (
                  <option key={u.id} value={u.id}>
                    {u.code}
                    {u.factor !== "1" ? ` (${formatQuantity(u.factor)} ${item?.product.base_unit_code})` : ""}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Quantity" htmlFor="po-qty">
              <Input id="po-qty" inputMode="decimal" value={quantity} onChange={(e) => setQuantity(e.target.value)} />
            </Field>
            <Field label="Unit price" htmlFor="po-price" hint="Per order unit, before discount">
              <Input id="po-price" inputMode="decimal" value={price} onChange={(e) => setPrice(e.target.value)} />
            </Field>
            <Field label="Discount %" htmlFor="po-discount">
              <Input id="po-discount" inputMode="decimal" value={discount} onChange={(e) => setDiscount(e.target.value)} />
            </Field>
            <div className="flex items-end">
              <Button
                type="button"
                variant="secondary"
                disabled={!canAdd}
                onClick={() => {
                  if (!item) return;
                  setLines([...lines, { key: nextKey++, item, unit, unitCode: units.find((u) => u.id === unit)?.code ?? "", quantity, price, discount }]);
                  setItem(null);
                  setPickerKey((k) => k + 1);
                  setQuantity("");
                  setPrice("");
                  setDiscount("");
                }}
              >
                Add line
              </Button>
            </div>
          </div>
        </div>
        <div className="mt-4 flex flex-wrap gap-2">
          <Button disabled={!supplier || !warehouse || !lines.length || create.isPending} onClick={() => create.mutate(true)}>
            Submit order
          </Button>
          <Button variant="secondary" disabled={!supplier || !warehouse || !lines.length || create.isPending} onClick={() => create.mutate(false)}>
            Save draft
          </Button>
          <Button variant="ghost" onClick={onCancel}>
            Cancel
          </Button>
        </div>
        <div className="mt-2">
          <ErrorNotice error={create.error} />
        </div>
      </Card>
    </div>
  );
}
