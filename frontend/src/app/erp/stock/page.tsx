"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import { ItemPicker, type PickedItem } from "@/components/catalog/item-picker";
import { Pager, usePageInRange } from "@/components/erp/pager";
import { WarehouseSelect } from "@/components/inventory/parts";
import { Badge, Button, Card, EmptyState, ErrorNotice, Field, Input, Loading, PageHeader, Table, Td } from "@/components/ui";
import { api, type Paginated } from "@/lib/api";
import { formatQuantity, isDecimal } from "@/lib/decimal";
import { useWarehouses, type ReorderRule, type StockLevel } from "@/lib/inventory";
import { canAnywhere, canInWarehouse, canOrganizationWide } from "@/lib/permissions";
import { useMe } from "@/lib/session";
import { useUrlFlag, useUrlPage, useUrlState, useUrlText } from "@/lib/url-state";

export default function StockPage() {
  const { data: me } = useMe();
  const [warehouse, setWarehouse] = useUrlState("warehouse");
  const [search, setSearch] = useUrlText("q");
  const [lowOnly, setLowOnly] = useUrlFlag("low");
  const [page, setPage] = useUrlPage();
  const params: Record<string, string> = { page: String(page) };
  if (warehouse) params.warehouse = warehouse;
  if (search.trim()) params.search = search.trim();
  if (lowOnly) params.low = "true";
  const levels = useQuery({ placeholderData: keepPreviousData,
    queryKey: ["stock-levels", params],
    queryFn: () => api<Paginated<StockLevel>>("/stock-levels/", { params }),
  });
  usePageInRange(levels, page, setPage);
  const exportParams = new URLSearchParams({ ...params, page: "" });
  exportParams.delete("page");
  const canExport = canAnywhere(me, "reports.export");

  return (
    <>
      <PageHeader
        title="Stock"
        description="On hand, reserved and available by warehouse, with incoming purchase orders and transfers on the way. Quantities are in each item's base unit."
        actions={
          <div className="flex flex-wrap gap-2">
            <Link className="text-sm text-blue hover:underline" href="/erp/stock/movements">
              Movements
            </Link>
            {canOrganizationWide(me, "products.view_cost") && canOrganizationWide(me, "inventory.view") ? (
              <Link className="text-sm text-blue hover:underline" href="/erp/stock/valuation">
                Valuation
              </Link>
            ) : null}
          </div>
        }
      />
      <Card>
        <div className="mb-4 grid gap-3 sm:grid-cols-[1fr_1fr_auto_auto] sm:items-end">
          <WarehouseSelect id="stock-warehouse" label="Warehouse" value={warehouse} allowAll onChange={(v) => { setWarehouse(v); setPage(1); }} />
          <Field label="Search" htmlFor="stock-search">
            <Input id="stock-search" placeholder="SKU or name" value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} />
          </Field>
          <label className="flex items-center gap-2 pb-2 text-sm">
            <input type="checkbox" checked={lowOnly} onChange={(e) => { setLowOnly(e.target.checked); setPage(1); }} />
            Low stock only
          </label>
          {canExport ? (
            <a className="pb-2 text-sm text-blue hover:underline" href={`/api/v1/stock-levels/export/?${exportParams}`}>
              Download CSV
            </a>
          ) : null}
        </div>
        {levels.isPending ? (
          <Loading />
        ) : levels.error ? (
          <ErrorNotice error={levels.error} />
        ) : levels.data.results.length === 0 ? (
          <EmptyState>{lowOnly ? "Nothing is below its minimum." : "No stock recorded yet."}</EmptyState>
        ) : (
          <>
            <Table stale={levels.isPlaceholderData} head={["Warehouse", "SKU", "Item", "On hand", "Reserved", "Available", "Damaged", "Incoming", "In transit", "Minimum", ""]}>
              {levels.data.results.map((r) => (
                <tr key={`${r.warehouse}-${r.variant}`}>
                  <Td className="font-mono text-xs">{r.warehouse_code}</Td>
                  <Td className="font-mono text-xs">{r.sku}</Td>
                  <Td>{r.item_name}</Td>
                  <Td>
                    {formatQuantity(r.on_hand)} <span className="text-xs text-muted">{r.unit}</span>
                  </Td>
                  <Td>{formatQuantity(r.reserved)}</Td>
                  <Td className="font-medium" >{formatQuantity(r.available)}</Td>
                  <Td>{formatQuantity(r.damaged)}</Td>
                  <Td>{formatQuantity(r.incoming)}</Td>
                  <Td>{formatQuantity(r.in_transit)}</Td>
                  <Td>{r.min_quantity ? formatQuantity(r.min_quantity) : "—"}</Td>
                  <Td>
                    {r.low ? (
                      <span title={`Suggested order: ${formatQuantity(r.suggested_order)} ${r.unit}`}>
                        <Badge tone="danger">Low · order {formatQuantity(r.suggested_order)}</Badge>
                      </span>
                    ) : null}
                  </Td>
                </tr>
              ))}
            </Table>
            <Pager page={page} count={levels.data.count} onChange={setPage} />
          </>
        )}
      </Card>
      {canAnywhere(me, "inventory.view") ? <ReorderRules canEdit={canAnywhere(me, "inventory.adjust")} /> : null}
    </>
  );
}

function ReorderRules({ canEdit }: { canEdit: boolean }) {
  const { data: me } = useMe();
  const client = useQueryClient();
  const warehouses = useWarehouses();
  const rules = useQuery({ queryKey: ["reorder-rules"], queryFn: () => api<Paginated<ReorderRule>>("/reorder-rules/") });
  const [warehouse, setWarehouse] = useState("");
  const [item, setItem] = useState<PickedItem | null>(null);
  const [minimum, setMinimum] = useState("");
  const [reorder, setReorder] = useState("");
  const refresh = () => {
    client.invalidateQueries({ queryKey: ["reorder-rules"] });
    client.invalidateQueries({ queryKey: ["stock-levels"] });
  };
  const create = useMutation({
    mutationFn: () =>
      api("/reorder-rules/", {
        method: "POST",
        body: { warehouse, variant: item?.variant.id, min_quantity: minimum, reorder_quantity: reorder || "0" },
      }),
    onSuccess: () => {
      setMinimum("");
      setReorder("");
      refresh();
    },
  });
  const remove = useMutation({ mutationFn: (id: string) => api(`/reorder-rules/${id}/`, { method: "DELETE" }), onSuccess: refresh });
  const editable = (warehouseId: string) =>
    canInWarehouse(me, "inventory.adjust", (warehouses.data ?? []).find((w) => w.id === warehouseId));

  return (
    <div className="mt-6">
      <Card title="Reorder levels">
        <p className="mb-3 text-sm text-muted">
          An item is low when its available stock in a warehouse is at or below the minimum. The suggested order covers the gap after incoming stock, and is at least the reorder quantity.
        </p>
        {rules.isPending ? (
          <Loading />
        ) : rules.error ? (
          <ErrorNotice error={rules.error} />
        ) : rules.data.results.length === 0 ? (
          <EmptyState>No reorder levels yet.</EmptyState>
        ) : (
          <Table head={["Warehouse", "SKU", "Item", "Minimum", "Reorder quantity", ""]}>
            {rules.data.results.map((r) => (
              <tr key={r.id}>
                <Td className="font-mono text-xs">{r.warehouse_code}</Td>
                <Td className="font-mono text-xs">{r.sku}</Td>
                <Td>{r.item_name}</Td>
                <Td>
                  {formatQuantity(r.min_quantity)} <span className="text-xs text-muted">{r.unit}</span>
                </Td>
                <Td>{formatQuantity(r.reorder_quantity)}</Td>
                <Td className="text-right">
                  {canEdit && editable(r.warehouse) ? (
                    <Button variant="ghost" onClick={() => remove.mutate(r.id)} aria-label={`Remove reorder level for ${r.sku} in ${r.warehouse_code}`}>
                      Remove
                    </Button>
                  ) : null}
                </Td>
              </tr>
            ))}
          </Table>
        )}
        {canEdit ? (
          <form
            className="mt-4 grid gap-3 lg:grid-cols-[1fr_2fr_1fr_1fr_auto] lg:items-end"
            onSubmit={(e) => {
              e.preventDefault();
              if (warehouse && item && isDecimal(minimum)) create.mutate();
            }}
          >
            <WarehouseSelect id="rule-warehouse" label="Warehouse" value={warehouse} onChange={setWarehouse} only={editable} />
            <ItemPicker id="rule-item" onPick={setItem} />
            <Field label={`Minimum${item ? ` (${item.product.base_unit_code})` : ""}`} htmlFor="rule-min">
              <Input id="rule-min" inputMode="decimal" value={minimum} onChange={(e) => setMinimum(e.target.value)} />
            </Field>
            <Field label="Reorder quantity" htmlFor="rule-reorder">
              <Input id="rule-reorder" inputMode="decimal" value={reorder} onChange={(e) => setReorder(e.target.value)} />
            </Field>
            <Button type="submit" disabled={create.isPending || !warehouse || !item}>
              Add level
            </Button>
          </form>
        ) : null}
        <div className="mt-2">
          <ErrorNotice error={create.error ?? remove.error} />
        </div>
      </Card>
    </div>
  );
}
