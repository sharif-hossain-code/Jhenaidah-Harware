"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { DocumentList } from "@/components/inventory/document-list";
import { StockLineEditor, type DraftLine } from "@/components/inventory/line-editor";
import { WarehouseSelect } from "@/components/inventory/parts";
import { Button, Card, ErrorNotice, Field, Input, PageHeader } from "@/components/ui";
import { api } from "@/lib/api";
import { useWarehouses, type PurchaseRequest } from "@/lib/inventory";
import { canAnywhere, canInWarehouse } from "@/lib/permissions";
import { useMe } from "@/lib/session";

export default function PurchaseRequestsPage() {
  const { data: me } = useMe();
  const [creating, setCreating] = useState(false);
  return (
    <>
      <PageHeader
        title="Purchase requests"
        description="Ask for stock to be bought. Once approved by someone else, a request becomes a draft purchase order for a chosen supplier."
        actions={canAnywhere(me, "purchasing.create") && !creating ? <Button onClick={() => setCreating(true)}>New request</Button> : null}
      />
      {creating ? <NewRequest onCancel={() => setCreating(false)} /> : null}
      <DocumentList<PurchaseRequest>
        path="/purchase-requests/"
        queryKey="purchase-requests"
        basePath="/erp/purchase-requests"
        statuses={[
          ["draft", "Draft"],
          ["submitted", "Waiting for approval"],
          ["approved", "Approved"],
          ["rejected", "Rejected"],
          ["ordered", "Ordered"],
        ]}
        empty="No purchase requests yet."
        columns={[
          { head: "Warehouse", cell: (r) => <span className="font-mono text-xs">{r.warehouse_code}</span> },
          { head: "Needed by", cell: (r) => r.needed_by ?? "—" },
          { head: "Order", cell: (r) => r.purchase_order_number ?? "—" },
        ]}
      />
    </>
  );
}

function NewRequest({ onCancel }: { onCancel: () => void }) {
  const { data: me } = useMe();
  const router = useRouter();
  const client = useQueryClient();
  const warehouses = useWarehouses();
  const [warehouse, setWarehouse] = useState("");
  const [neededBy, setNeededBy] = useState("");
  const [note, setNote] = useState("");
  const [lines, setLines] = useState<DraftLine[]>([]);
  const create = useMutation({
    mutationFn: () =>
      api<PurchaseRequest>("/purchase-requests/", {
        method: "POST",
        body: { warehouse, needed_by: neededBy || null, note, submit: true, lines: lines.map((l) => ({ variant: l.variant, quantity: l.quantity })) },
      }),
    onSuccess: (r) => {
      client.invalidateQueries({ queryKey: ["purchase-requests"] });
      router.push(`/erp/purchase-requests/${r.id}`);
    },
  });
  const allowed = (id: string) => canInWarehouse(me, "purchasing.create", (warehouses.data ?? []).find((w) => w.id === id));
  return (
    <div className="mb-6">
      <Card title="New purchase request">
        <div className="mb-4 grid gap-3 sm:grid-cols-3">
          <WarehouseSelect id="pr-warehouse" label="For warehouse" value={warehouse} onChange={setWarehouse} only={allowed} />
          <Field label="Needed by" htmlFor="pr-needed">
            <Input id="pr-needed" type="date" value={neededBy} onChange={(e) => setNeededBy(e.target.value)} />
          </Field>
          <Field label="Note" htmlFor="pr-note">
            <Input id="pr-note" value={note} onChange={(e) => setNote(e.target.value)} />
          </Field>
        </div>
        {warehouse ? <StockLineEditor idPrefix="pr" warehouse={warehouse} mode="in" lines={lines} onChange={setLines} /> : null}
        <div className="mt-4 flex gap-2">
          <Button disabled={!warehouse || !lines.length || create.isPending} onClick={() => create.mutate()}>
            Submit request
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
