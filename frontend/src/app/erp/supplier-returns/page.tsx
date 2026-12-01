"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { DocumentList } from "@/components/inventory/document-list";
import { StockLineEditor, lineBody, type DraftLine } from "@/components/inventory/line-editor";
import { WarehouseSelect } from "@/components/inventory/parts";
import { Button, Card, ErrorNotice, Field, Input, PageHeader, Select } from "@/components/ui";
import { api } from "@/lib/api";
import { formatQuantity } from "@/lib/decimal";
import { useSuppliers, useWarehouses, type SupplierReturn } from "@/lib/inventory";
import { canAnywhere, canInWarehouse } from "@/lib/permissions";
import { useMe } from "@/lib/session";

export default function SupplierReturnsPage() {
  const { data: me } = useMe();
  const [creating, setCreating] = useState(false);
  return (
    <>
      <PageHeader
        title="Supplier returns"
        description="Goods sent back to a supplier leave stock at their average cost as soon as the return is saved."
        actions={canAnywhere(me, "purchasing.return") && !creating ? <Button onClick={() => setCreating(true)}>New return</Button> : null}
      />
      {creating ? <NewReturn onDone={() => setCreating(false)} /> : null}
      <DocumentList<SupplierReturn>
        path="/supplier-returns/"
        queryKey="supplier-returns"
        basePath={null}
        empty="No supplier returns."
        columns={[
          { head: "Supplier", cell: (r) => r.supplier_name },
          { head: "Warehouse", cell: (r) => <span className="font-mono text-xs">{r.warehouse_code}</span> },
          { head: "Items", cell: (r) => r.lines.map((l) => `${l.sku} × ${formatQuantity(l.quantity)} ${l.unit}`).join(", ") },
          { head: "Reason", cell: (r) => r.reason },
        ]}
      />
    </>
  );
}

function NewReturn({ onDone }: { onDone: () => void }) {
  const { data: me } = useMe();
  const client = useQueryClient();
  const suppliers = useSuppliers();
  const warehouses = useWarehouses();
  const [supplier, setSupplier] = useState("");
  const [warehouse, setWarehouse] = useState("");
  const [reason, setReason] = useState("");
  const [lines, setLines] = useState<DraftLine[]>([]);
  const create = useMutation({
    mutationFn: () =>
      api<SupplierReturn>("/supplier-returns/", { method: "POST", body: { supplier, warehouse, reason, lines: lines.map((l) => lineBody(l)) } }),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["supplier-returns"] });
      onDone();
    },
  });
  const allowed = (id: string) => canInWarehouse(me, "purchasing.return", (warehouses.data ?? []).find((w) => w.id === id));
  return (
    <div className="mb-6">
      <Card title="New supplier return">
        <div className="mb-4 grid gap-3 sm:grid-cols-3">
          <Field label="Supplier" htmlFor="rtn-supplier">
            <Select id="rtn-supplier" value={supplier} onChange={(e) => setSupplier(e.target.value)}>
              <option value="">Choose…</option>
              {(suppliers.data ?? []).map((s) => (
                <option key={s.id} value={s.id}>
                  {s.code} · {s.name}
                </option>
              ))}
            </Select>
          </Field>
          <WarehouseSelect id="rtn-warehouse" label="From warehouse" value={warehouse} onChange={(v) => { setWarehouse(v); setLines([]); }} only={allowed} />
          <Field label="Reason" htmlFor="rtn-reason">
            <Input id="rtn-reason" value={reason} onChange={(e) => setReason(e.target.value)} />
          </Field>
        </div>
        {warehouse ? <StockLineEditor idPrefix="rtn" warehouse={warehouse} mode="out" lines={lines} onChange={setLines} /> : null}
        <div className="mt-4 flex gap-2">
          <Button disabled={!supplier || !warehouse || !reason.trim() || !lines.length || create.isPending} onClick={() => create.mutate()}>
            Return goods
          </Button>
          <Button variant="ghost" onClick={onDone}>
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
