"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { DocumentList } from "@/components/inventory/document-list";
import { StockLineEditor, lineBody, type DraftLine } from "@/components/inventory/line-editor";
import { WarehouseSelect } from "@/components/inventory/parts";
import { Button, Card, ErrorNotice, Field, Input, PageHeader } from "@/components/ui";
import { api } from "@/lib/api";
import { useWarehouses, type Transfer } from "@/lib/inventory";
import { canAnywhere, canInWarehouse } from "@/lib/permissions";
import { useMe } from "@/lib/session";

const STATUSES: [string, string][] = [
  ["draft", "Draft"],
  ["approved", "Approved"],
  ["dispatched", "Dispatched"],
  ["partially_received", "Partially received"],
  ["received", "Received"],
  ["cancelled", "Cancelled"],
];

export default function TransfersPage() {
  const { data: me } = useMe();
  const [creating, setCreating] = useState(false);
  return (
    <>
      <PageHeader
        title="Stock transfers"
        description="Move stock between warehouses: approve, dispatch, then receive at the other end (in one go or in parts)."
        actions={
          canAnywhere(me, "inventory.transfer") && !creating ? <Button onClick={() => setCreating(true)}>New transfer</Button> : null
        }
      />
      {creating ? <NewTransfer onCancel={() => setCreating(false)} /> : null}
      <DocumentList<Transfer>
        path="/stock-transfers/"
        queryKey="stock-transfers"
        basePath="/erp/transfers"
        statuses={STATUSES}
        empty="No transfers yet."
        columns={[
          { head: "From", cell: (t) => <span className="font-mono text-xs">{t.from_warehouse_code}</span> },
          { head: "To", cell: (t) => <span className="font-mono text-xs">{t.to_warehouse_code}</span> },
          { head: "Created by", cell: (t) => t.created_by_name ?? "—" },
        ]}
      />
    </>
  );
}

function NewTransfer({ onCancel }: { onCancel: () => void }) {
  const { data: me } = useMe();
  const router = useRouter();
  const client = useQueryClient();
  const warehouses = useWarehouses();
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [note, setNote] = useState("");
  const [lines, setLines] = useState<DraftLine[]>([]);
  const create = useMutation({
    mutationFn: () =>
      api<Transfer>("/stock-transfers/", {
        method: "POST",
        body: { from_warehouse: from, to_warehouse: to, note, lines: lines.map((l) => lineBody(l, "from_location")) },
      }),
    onSuccess: (t) => {
      client.invalidateQueries({ queryKey: ["stock-transfers"] });
      router.push(`/erp/transfers/${t.id}`);
    },
  });
  const canSend = (id: string) => canInWarehouse(me, "inventory.transfer", (warehouses.data ?? []).find((w) => w.id === id));
  return (
    <div className="mb-6">
      <Card title="New transfer">
        <div className="mb-4 grid gap-3 sm:grid-cols-3">
          <WarehouseSelect id="trf-from" label="From warehouse" value={from} onChange={(v) => { setFrom(v); setLines([]); }} only={canSend} />
          <WarehouseSelect id="trf-to" label="To warehouse" value={to} onChange={setTo} destinations only={(id) => id !== from} />
          <Field label="Note" htmlFor="trf-note">
            <Input id="trf-note" value={note} onChange={(e) => setNote(e.target.value)} />
          </Field>
        </div>
        {from ? (
          <StockLineEditor idPrefix="trf" warehouse={from} mode="out" lines={lines} onChange={setLines} />
        ) : (
          <p className="text-sm text-muted">Choose the warehouse the stock leaves from.</p>
        )}
        <div className="mt-4 flex gap-2">
          <Button disabled={!from || !to || !lines.length || create.isPending} onClick={() => create.mutate()}>
            Create transfer
          </Button>
          <Button variant="secondary" onClick={onCancel}>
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
