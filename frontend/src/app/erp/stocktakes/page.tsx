"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { DocumentList } from "@/components/inventory/document-list";
import { WarehouseSelect } from "@/components/inventory/parts";
import { Button, Card, ErrorNotice, Field, Input, PageHeader, Select } from "@/components/ui";
import { api } from "@/lib/api";
import { useLocations, useWarehouses, type Stocktake } from "@/lib/inventory";
import { canAnywhere, canInWarehouse } from "@/lib/permissions";
import { useMe } from "@/lib/session";

export default function StocktakesPage() {
  const { data: me } = useMe();
  return (
    <>
      <PageHeader
        title="Stocktakes"
        description="Count a warehouse or one location. Starting a count records what the system expects; posting applies the difference you counted."
      />
      {canAnywhere(me, "inventory.stocktake") ? <StartCount /> : null}
      <DocumentList<Stocktake>
        path="/stocktakes/"
        queryKey="stocktakes"
        basePath="/erp/stocktakes"
        statuses={[
          ["counting", "Counting"],
          ["posted", "Posted"],
          ["cancelled", "Cancelled"],
        ]}
        empty="No stocktakes yet."
        columns={[
          { head: "Warehouse", cell: (s) => <span className="font-mono text-xs">{s.warehouse_code}</span> },
          { head: "Location", cell: (s) => s.location_code ?? "All" },
          { head: "Started by", cell: (s) => s.created_by_name ?? "—" },
        ]}
      />
    </>
  );
}

function StartCount() {
  const { data: me } = useMe();
  const router = useRouter();
  const client = useQueryClient();
  const warehouses = useWarehouses();
  const [warehouse, setWarehouse] = useState("");
  const [location, setLocation] = useState("");
  const [note, setNote] = useState("");
  const locations = useLocations(warehouse);
  const start = useMutation({
    mutationFn: () => api<Stocktake>("/stocktakes/", { method: "POST", body: { warehouse, location: location || null, note } }),
    onSuccess: (s) => {
      client.invalidateQueries({ queryKey: ["stocktakes"] });
      router.push(`/erp/stocktakes/${s.id}`);
    },
  });
  const allowed = (id: string) => canInWarehouse(me, "inventory.stocktake", (warehouses.data ?? []).find((w) => w.id === id));
  return (
    <div className="mb-6">
      <Card title="Start a count">
        <form
          className="grid gap-3 sm:grid-cols-[1fr_1fr_2fr_auto] sm:items-end"
          onSubmit={(e) => {
            e.preventDefault();
            if (warehouse) start.mutate();
          }}
        >
          <WarehouseSelect id="stk-warehouse" label="Warehouse" value={warehouse} onChange={(v) => { setWarehouse(v); setLocation(""); }} only={allowed} />
          <Field label="Location" htmlFor="stk-location">
            <Select id="stk-location" value={location} onChange={(e) => setLocation(e.target.value)}>
              <option value="">Whole warehouse</option>
              {(locations.data ?? []).map((l) => (
                <option key={l.id} value={l.id}>
                  {l.code}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Note" htmlFor="stk-note">
            <Input id="stk-note" value={note} onChange={(e) => setNote(e.target.value)} />
          </Field>
          <Button type="submit" disabled={!warehouse || start.isPending}>
            Start count
          </Button>
        </form>
        <div className="mt-2">
          <ErrorNotice error={start.error} />
        </div>
      </Card>
    </div>
  );
}
