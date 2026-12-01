"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useParams } from "next/navigation";
import { useState } from "react";

import { ItemPicker, type PickedItem } from "@/components/catalog/item-picker";
import { BackLink, Facts, StatusBadge } from "@/components/inventory/parts";
import { Button, Card, EmptyState, ErrorNotice, Field, Input, Loading, PageHeader, Select, Table, Td } from "@/components/ui";
import { api } from "@/lib/api";
import { formatQuantity, isDecimal } from "@/lib/decimal";
import { useLocations, useWarehouses, type Stocktake } from "@/lib/inventory";
import { canInWarehouse, formatDateTime } from "@/lib/permissions";
import { useMe } from "@/lib/session";

export default function StocktakePage() {
  const { id } = useParams<{ id: string }>();
  const { data: me } = useMe();
  const client = useQueryClient();
  const warehouses = useWarehouses();
  const stocktake = useQuery({ queryKey: ["stocktakes", id], queryFn: () => api<Stocktake>(`/stocktakes/${id}/`) });
  const [counts, setCounts] = useState<Record<string, string>>({});
  const save = (s: Stocktake) => {
    client.setQueryData(["stocktakes", id], s);
    client.invalidateQueries({ queryKey: ["stocktakes"] });
  };
  const saveCounts = useMutation({
    mutationFn: () =>
      api<Stocktake>(`/stocktakes/${id}/counts/`, {
        method: "POST",
        body: { counts: Object.entries(counts).map(([line, value]) => ({ line, counted_quantity: value.trim() === "" ? null : value.trim() })) },
      }),
    onSuccess: (s) => {
      setCounts({});
      save(s);
    },
  });
  const step = useMutation({
    mutationFn: (name: string) => api<Stocktake>(`/stocktakes/${id}/${name}/`, { method: "POST" }),
    onSuccess: save,
  });
  if (stocktake.isPending) return <Loading />;
  if (stocktake.error) return <ErrorNotice error={stocktake.error} />;
  const s = stocktake.data;
  const warehouse = (warehouses.data ?? []).find((w) => w.id === s.warehouse);
  const counting = s.status === "counting";
  const canCount = counting && canInWarehouse(me, "inventory.stocktake", warehouse);
  const canPost = counting && canInWarehouse(me, "inventory.approve", warehouse);
  const dirty = Object.keys(counts).length > 0;
  const valid = Object.values(counts).every((v) => v.trim() === "" || isDecimal(v));
  const uncounted = s.lines.filter((l) => l.counted_quantity === null).length;
  return (
    <>
      <BackLink href="/erp/stocktakes">Stocktakes</BackLink>
      <PageHeader
        title={`Stocktake ${s.number}`}
        description={`${s.warehouse_code}${s.location_code ? ` / ${s.location_code}` : ""}${s.note ? ` · ${s.note}` : ""}`}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge status={s.status} label={s.status_label} main />
            {canPost ? (
              <Button disabled={step.isPending || dirty || uncounted > 0} onClick={() => step.mutate("post")}>
                Post differences
              </Button>
            ) : null}
            {canCount ? (
              <Button variant="secondary" disabled={step.isPending} onClick={() => step.mutate("cancel")}>
                Cancel count
              </Button>
            ) : null}
          </div>
        }
      />
      <ErrorNotice error={step.error ?? saveCounts.error} />
      <Facts
        items={[
          ["Started by", s.created_by_name],
          ["Started", formatDateTime(s.created_at)],
          ["Posted by", s.posted_by_name],
          ["Lines to count", counting ? String(uncounted) : "—"],
        ]}
      />
      <Card title="Count sheet">
        {s.lines.length === 0 ? (
          <EmptyState>Nothing was expected here. Add what you find below.</EmptyState>
        ) : (
          <Table head={["Location", "SKU", "Item", "Lot", "Expected", "Counted", "Difference"]}>
            {s.lines.map((l) => (
              <tr key={l.id}>
                <Td className="font-mono text-xs">{l.location_code}</Td>
                <Td className="font-mono text-xs">{l.sku}</Td>
                <Td>{l.item_name}</Td>
                <Td className="text-xs">{l.lot_number ?? "—"}</Td>
                <Td>
                  {formatQuantity(l.expected_quantity)} <span className="text-xs text-muted">{l.unit}</span>
                </Td>
                <Td>
                  {canCount ? (
                    <Input
                      aria-label={`Counted quantity for ${l.sku} at ${l.location_code}`}
                      inputMode="decimal"
                      className="w-28"
                      value={counts[l.id] ?? (l.counted_quantity ? formatQuantity(l.counted_quantity) : "")}
                      onChange={(e) => setCounts((c) => ({ ...c, [l.id]: e.target.value }))}
                    />
                  ) : (
                    formatQuantity(l.counted_quantity)
                  )}
                </Td>
                <Td className={Number(l.posted_variance ?? l.variance ?? 0) < 0 ? "text-danger" : Number(l.posted_variance ?? l.variance ?? 0) > 0 ? "text-success" : ""}>
                  {formatQuantity(l.posted_variance ?? l.variance)}
                </Td>
              </tr>
            ))}
          </Table>
        )}
        {canCount ? (
          <div className="mt-4 flex items-center gap-3">
            <Button disabled={!dirty || !valid || saveCounts.isPending} onClick={() => saveCounts.mutate()}>
              Save counts
            </Button>
            {dirty ? <span className="text-sm text-muted">Unsaved counts</span> : null}
          </div>
        ) : null}
      </Card>
      {canCount ? <AddFound stocktake={s} onSaved={save} /> : null}
    </>
  );
}

function AddFound({ stocktake, onSaved }: { stocktake: Stocktake; onSaved: (s: Stocktake) => void }) {
  const locations = useLocations(stocktake.location ? "" : stocktake.warehouse);
  const [item, setItem] = useState<PickedItem | null>(null);
  const [pickerKey, setPickerKey] = useState(0);
  const [location, setLocation] = useState("");
  const [lot, setLot] = useState("");
  const [quantity, setQuantity] = useState("");
  const add = useMutation({
    mutationFn: () =>
      api<Stocktake>(`/stocktakes/${stocktake.id}/add-line/`, {
        method: "POST",
        body: { variant: item?.variant.id, location: location || stocktake.location, lot_number: lot, counted_quantity: quantity },
      }),
    onSuccess: (s) => {
      setItem(null);
      setPickerKey((k) => k + 1);
      setQuantity("");
      setLot("");
      onSaved(s);
    },
  });
  return (
    <div className="mt-6">
      <Card title="Found something not on the sheet?">
        <div className="grid gap-3 lg:grid-cols-2">
          <ItemPicker key={pickerKey} id="found-item" onPick={setItem} />
          <div className="grid gap-3 sm:grid-cols-2">
            {stocktake.location ? null : (
              <Field label="Location" htmlFor="found-location">
                <Select id="found-location" value={location} onChange={(e) => setLocation(e.target.value)}>
                  <option value="">Default (MAIN)</option>
                  {(locations.data ?? []).map((l) => (
                    <option key={l.id} value={l.id}>
                      {l.code}
                    </option>
                  ))}
                </Select>
              </Field>
            )}
            {item?.product.tracking === "lot" ? (
              <Field label="Lot number" htmlFor="found-lot">
                <Input id="found-lot" value={lot} onChange={(e) => setLot(e.target.value)} />
              </Field>
            ) : null}
            <Field label={`Counted${item ? ` (${item.product.base_unit_code})` : ""}`} htmlFor="found-qty">
              <Input id="found-qty" inputMode="decimal" value={quantity} onChange={(e) => setQuantity(e.target.value)} />
            </Field>
            <div className="flex items-end">
              <Button disabled={!item || !isDecimal(quantity) || add.isPending} onClick={() => add.mutate()}>
                Add to count
              </Button>
            </div>
          </div>
        </div>
        <div className="mt-2">
          <ErrorNotice error={add.error} />
        </div>
      </Card>
    </div>
  );
}
