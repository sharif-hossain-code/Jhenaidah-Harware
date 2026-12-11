"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { Pager, usePageInRange } from "@/components/erp/pager";
import { BackLink, WarehouseSelect } from "@/components/inventory/parts";
import { Button, Card, EmptyState, ErrorNotice, Field, Input, Loading, PageHeader, Select, Table, Td } from "@/components/ui";
import { api, type Paginated } from "@/lib/api";
import { formatPrice, formatQuantity } from "@/lib/decimal";
import { useWarehouses, type StockMovement } from "@/lib/inventory";
import { canAnywhere, canInWarehouse, formatDateTime } from "@/lib/permissions";
import { useMe } from "@/lib/session";
import { useUrlPage, useUrlState, useUrlText } from "@/lib/url-state";

const TYPES: [string, string][] = [
  ["", "All types"],
  ["opening", "Opening stock"],
  ["purchase_receipt", "Purchase receipt"],
  ["supplier_return", "Supplier return"],
  ["transfer_out", "Transfer out"],
  ["transfer_in", "Transfer in"],
  ["adjustment_in", "Adjustment in"],
  ["adjustment_out", "Adjustment out"],
  ["stocktake_gain", "Stocktake gain"],
  ["stocktake_loss", "Stocktake loss"],
  ["damage", "Moved to damaged"],
  ["write_off", "Written off"],
  ["reserve", "Reserved"],
  ["unreserve", "Reservation released"],
  ["reversal", "Reversal"],
];
const REVERSIBLE = new Set(["opening", "adjustment_in", "adjustment_out"]);

export default function MovementsPage() {
  const { data: me } = useMe();
  const client = useQueryClient();
  const warehouses = useWarehouses();
  const [warehouse, setWarehouse] = useUrlState("warehouse");
  const [type, setType] = useUrlState("type");
  const [search, setSearch] = useUrlText("q");
  const [dateFrom, setDateFrom] = useUrlState("from");
  const [dateTo, setDateTo] = useUrlState("to");
  const [page, setPage] = useUrlPage();
  const filters: Record<string, string> = {};
  if (warehouse) filters.warehouse = warehouse;
  if (type) filters.movement_type = type;
  if (search.trim()) filters.search = search.trim();
  if (dateFrom) filters.date_from = dateFrom;
  if (dateTo) filters.date_to = dateTo;
  const movements = useQuery({ placeholderData: keepPreviousData,
    queryKey: ["stock-movements", filters, page],
    queryFn: () => api<Paginated<StockMovement>>("/stock-movements/", { params: { ...filters, page: String(page) } }),
  });
  usePageInRange(movements, page, setPage);
  const reverse = useMutation({
    mutationFn: ({ id, reason }: { id: number; reason: string }) =>
      api(`/stock-movements/${id}/reverse/`, { method: "POST", body: { reason } }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["stock-movements"] }),
  });
  const [reversing, setReversing] = useState<number | null>(null);
  const [reason, setReason] = useState("");
  const canApprove = (warehouseId: string) =>
    canInWarehouse(me, "inventory.approve", (warehouses.data ?? []).find((w) => w.id === warehouseId));
  const showCost = movements.data?.results.some((m) => m.value !== undefined);
  const head = ["Posted", "Warehouse", "SKU", "Type", "Quantity", "Balance after", "Document", "By"];
  if (showCost) head.splice(6, 0, "Value (QAR)");
  head.push("");

  return (
    <>
      <BackLink href="/erp/stock">Stock</BackLink>
      <PageHeader
        title="Stock movements"
        description="Every change to stock, newest first. Movements are never edited: a mistake is corrected by a reversing movement."
      />
      <Card>
        <div className="mb-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-[1fr_1fr_1fr_auto_auto_auto] lg:items-end">
          <WarehouseSelect id="mv-warehouse" label="Warehouse" value={warehouse} allowAll onChange={(v) => { setWarehouse(v); setPage(1); }} />
          <Field label="Type" htmlFor="mv-type">
            <Select id="mv-type" value={type} onChange={(e) => { setType(e.target.value); setPage(1); }}>
              {TYPES.map(([v, l]) => (
                <option key={v} value={v}>
                  {l}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Search" htmlFor="mv-search">
            <Input id="mv-search" placeholder="SKU, item or document" value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} />
          </Field>
          <Field label="From" htmlFor="mv-from">
            <Input id="mv-from" type="date" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} />
          </Field>
          <Field label="To" htmlFor="mv-to">
            <Input id="mv-to" type="date" value={dateTo} onChange={(e) => setDateTo(e.target.value)} />
          </Field>
          {canAnywhere(me, "reports.export") ? (
            <a className="pb-2 text-sm text-blue hover:underline" href={`/api/v1/stock-movements/export/?${new URLSearchParams(filters)}`}>
              Download CSV
            </a>
          ) : null}
        </div>
        <ErrorNotice error={reverse.error} />
        {movements.isPending ? (
          <Loading />
        ) : movements.error ? (
          <ErrorNotice error={movements.error} />
        ) : movements.data.results.length === 0 ? (
          <EmptyState>No movements match.</EmptyState>
        ) : (
          <>
            <Table stale={movements.isPlaceholderData} head={head}>
              {movements.data.results.map((m) => (
                <tr key={m.id}>
                  <Td className="whitespace-nowrap text-xs">{formatDateTime(m.posted_at)}</Td>
                  <Td className="font-mono text-xs">
                    {m.warehouse_code}/{m.location_code}
                  </Td>
                  <Td>
                    <span className="font-mono text-xs">{m.sku}</span>
                    {m.lot_number ? <span className="block text-xs text-muted">Lot {m.lot_number}</span> : null}
                    {m.serials.length ? <span className="block text-xs text-muted">S/N {m.serials.join(", ")}</span> : null}
                  </Td>
                  <Td>
                    {m.movement_type_label}
                    {m.bucket !== "on_hand" ? <span className="block text-xs text-muted">{m.bucket.replace("_", " ")}</span> : null}
                  </Td>
                  <Td className={Number(m.quantity) < 0 ? "text-danger" : "text-success"}>
                    {Number(m.quantity) > 0 ? "+" : ""}
                    {formatQuantity(m.quantity)} <span className="text-xs text-muted">{m.unit}</span>
                  </Td>
                  <Td>{formatQuantity(m.bucket_balance_after)}</Td>
                  {showCost ? <Td>{formatPrice(m.value)}</Td> : null}
                  <Td className="text-xs">
                    {m.document_number || "—"}
                    {m.note ? <span className="block text-muted">{m.note}</span> : null}
                  </Td>
                  <Td className="text-xs">{m.posted_by_name ?? "—"}</Td>
                  <Td className="text-right">
                    {REVERSIBLE.has(m.movement_type) && !m.reversed && canApprove(m.warehouse) ? (
                      reversing === m.id ? (
                        <form
                          className="flex items-center gap-1"
                          onSubmit={(e) => {
                            e.preventDefault();
                            if (reason.trim()) reverse.mutate({ id: m.id, reason: reason.trim() }, { onSuccess: () => setReversing(null) });
                          }}
                        >
                          <Input aria-label="Reason for reversal" placeholder="Reason" value={reason} onChange={(e) => setReason(e.target.value)} />
                          <Button type="submit" variant="secondary" disabled={reverse.isPending}>
                            Reverse
                          </Button>
                        </form>
                      ) : (
                        <Button variant="ghost" onClick={() => { setReversing(m.id); setReason(""); }}>
                          Reverse…
                        </Button>
                      )
                    ) : m.reversed ? (
                      <span className="text-xs text-muted">Reversed</span>
                    ) : null}
                  </Td>
                </tr>
              ))}
            </Table>
            <Pager page={page} count={movements.data.count} onChange={setPage} />
          </>
        )}
      </Card>
    </>
  );
}
