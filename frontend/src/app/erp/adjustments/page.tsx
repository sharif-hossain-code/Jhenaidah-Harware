"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { DocumentList } from "@/components/inventory/document-list";
import { StockLineEditor, lineBody, type DraftLine } from "@/components/inventory/line-editor";
import { WarehouseSelect } from "@/components/inventory/parts";
import { Button, Card, ErrorNotice, Field, Input, PageHeader, Select } from "@/components/ui";
import { api } from "@/lib/api";
import { ADJUSTMENT_REASONS, useWarehouses, type Adjustment } from "@/lib/inventory";
import { canAnywhere, canInWarehouse } from "@/lib/permissions";
import { useMe } from "@/lib/session";

const STATUSES: [string, string][] = [
  ["draft", "Draft"],
  ["submitted", "Waiting for approval"],
  ["posted", "Approved and posted"],
  ["rejected", "Rejected"],
];

export default function AdjustmentsPage() {
  const { data: me } = useMe();
  const [creating, setCreating] = useState(false);
  return (
    <>
      <PageHeader
        title="Stock adjustments"
        description="Corrections with a reason. Someone other than the person who raised an adjustment approves it before stock changes."
        actions={canAnywhere(me, "inventory.adjust") && !creating ? <Button onClick={() => setCreating(true)}>New adjustment</Button> : null}
      />
      {creating ? <NewAdjustment onCancel={() => setCreating(false)} /> : null}
      <DocumentList<Adjustment>
        path="/stock-adjustments/"
        queryKey="stock-adjustments"
        basePath="/erp/adjustments"
        statuses={STATUSES}
        empty="No adjustments yet."
        columns={[
          { head: "Warehouse", cell: (a) => <span className="font-mono text-xs">{a.warehouse_code}</span> },
          { head: "Reason", cell: (a) => a.reason_label },
          { head: "Raised by", cell: (a) => a.created_by_name ?? "—" },
        ]}
      />
    </>
  );
}

function NewAdjustment({ onCancel }: { onCancel: () => void }) {
  const { data: me } = useMe();
  const router = useRouter();
  const client = useQueryClient();
  const warehouses = useWarehouses();
  const [warehouse, setWarehouse] = useState("");
  const [reason, setReason] = useState<string>("count_correction");
  const [note, setNote] = useState("");
  const [lines, setLines] = useState<DraftLine[]>([]);
  const sign = ADJUSTMENT_REASONS.find((r) => r.value === reason)?.sign ?? "any";
  const removes = reason === "theft_loss" || reason === "expiry";
  const create = useMutation({
    mutationFn: (submit: boolean) =>
      api<Adjustment>("/stock-adjustments/", {
        method: "POST",
        body: {
          warehouse,
          reason,
          note,
          submit,
          lines: lines.map((l) => ({ ...lineBody(l), quantity: removes ? `-${l.quantity}` : l.quantity })),
        },
      }),
    onSuccess: (a) => {
      client.invalidateQueries({ queryKey: ["stock-adjustments"] });
      router.push(`/erp/adjustments/${a.id}`);
    },
  });
  const allowed = (id: string) => canInWarehouse(me, "inventory.adjust", (warehouses.data ?? []).find((w) => w.id === id));
  const outMode = removes || reason === "damage" || reason === "write_off";
  return (
    <div className="mb-6">
      <Card title="New adjustment">
        <div className="mb-4 grid gap-3 sm:grid-cols-3">
          <WarehouseSelect id="adj-warehouse" label="Warehouse" value={warehouse} onChange={(v) => { setWarehouse(v); setLines([]); }} only={allowed} />
          <Field label="Reason" htmlFor="adj-reason">
            <Select id="adj-reason" value={reason} onChange={(e) => { setReason(e.target.value); setLines([]); }}>
              {ADJUSTMENT_REASONS.map((r) => (
                <option key={r.value} value={r.value}>
                  {r.label}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Note" htmlFor="adj-note">
            <Input id="adj-note" value={note} onChange={(e) => setNote(e.target.value)} />
          </Field>
        </div>
        <p className="mb-3 text-sm text-muted">
          {reason === "damage"
            ? "Moves stock from on hand to damaged. It keeps its value until written off."
            : reason === "write_off"
              ? "Removes damaged stock."
              : sign === "out"
                ? "Enter the quantities that were lost; they are removed from stock."
                : sign === "in"
                  ? "Enter the quantities to add."
                  : "Enter positive quantities to add and negative quantities to remove."}
        </p>
        {warehouse ? (
          <StockLineEditor
            key={`${warehouse}-${reason}`}
            idPrefix="adj"
            warehouse={warehouse}
            mode={outMode ? "out" : "in"}
            signed={sign === "any"}
            withCost={!outMode}
            lines={lines}
            onChange={setLines}
          />
        ) : (
          <p className="text-sm text-muted">Choose a warehouse.</p>
        )}
        <div className="mt-4 flex flex-wrap gap-2">
          <Button disabled={!warehouse || !lines.length || create.isPending} onClick={() => create.mutate(true)}>
            Submit for approval
          </Button>
          <Button variant="secondary" disabled={!warehouse || !lines.length || create.isPending} onClick={() => create.mutate(false)}>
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
