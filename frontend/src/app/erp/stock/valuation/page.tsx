"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { BackLink } from "@/components/inventory/parts";
import { Card, EmptyState, ErrorNotice, Field, Input, Loading, PageHeader, Table, Td } from "@/components/ui";
import { api } from "@/lib/api";
import { formatPrice, formatQuantity } from "@/lib/decimal";
import { canAnywhere } from "@/lib/permissions";
import { useMe } from "@/lib/session";

type Row = { variant: string; sku: string; item_name: string; unit: string; quantity: string; value: string; average_cost: string | null };

export default function ValuationPage() {
  const { data: me } = useMe();
  const [search, setSearch] = useState("");
  const params: Record<string, string> = search.trim() ? { search: search.trim() } : {};
  const valuation = useQuery({
    queryKey: ["stock-valuation", params],
    queryFn: () => api<{ total_value: string; results: Row[] }>("/stock-valuation/", { params }),
  });
  return (
    <>
      <BackLink href="/erp/stock">Stock</BackLink>
      <PageHeader
        title="Stock valuation"
        description="Weighted average cost across all warehouses. Every figure is the sum of posted movements, so it can be rebuilt from the ledger at any time. Stock in transit is not included."
      />
      <Card>
        <div className="mb-4 flex flex-wrap items-end gap-3">
          <Field label="Search" htmlFor="val-search">
            <Input id="val-search" placeholder="SKU or name" value={search} onChange={(e) => setSearch(e.target.value)} />
          </Field>
          {canAnywhere(me, "reports.export") ? (
            <a className="pb-2 text-sm text-blue hover:underline" href={`/api/v1/stock-valuation/?${new URLSearchParams({ ...params, export: "csv" })}`}>
              Download CSV
            </a>
          ) : null}
        </div>
        {valuation.isPending ? (
          <Loading />
        ) : valuation.error ? (
          <ErrorNotice error={valuation.error} />
        ) : valuation.data.results.length === 0 ? (
          <EmptyState>No valued stock.</EmptyState>
        ) : (
          <>
            <Table head={["SKU", "Item", "Quantity", "Average cost (QAR)", "Value (QAR)"]}>
              {valuation.data.results.map((r) => (
                <tr key={r.variant}>
                  <Td className="font-mono text-xs">{r.sku}</Td>
                  <Td>{r.item_name}</Td>
                  <Td>
                    {formatQuantity(r.quantity)} <span className="text-xs text-muted">{r.unit}</span>
                  </Td>
                  <Td>{formatPrice(r.average_cost)}</Td>
                  <Td>{formatPrice(r.value)}</Td>
                </tr>
              ))}
            </Table>
            <p className="mt-4 text-right text-sm">
              Total stock value: <span className="font-semibold" data-testid="valuation-total">{valuation.data.total_value} QAR</span>
            </p>
          </>
        )}
      </Card>
    </>
  );
}
