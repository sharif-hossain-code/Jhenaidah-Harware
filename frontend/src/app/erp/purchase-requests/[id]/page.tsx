"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";

import { BackLink, Facts, StatusBadge } from "@/components/inventory/parts";
import { Button, Card, ErrorNotice, Field, Loading, PageHeader, Select, Table, Td } from "@/components/ui";
import { api } from "@/lib/api";
import { formatQuantity } from "@/lib/decimal";
import { useSuppliers, useWarehouses, type PurchaseRequest } from "@/lib/inventory";
import { canInWarehouse, formatDateTime } from "@/lib/permissions";
import { useMe } from "@/lib/session";

export default function PurchaseRequestPage() {
  const { id } = useParams<{ id: string }>();
  const { data: me } = useMe();
  const client = useQueryClient();
  const warehouses = useWarehouses();
  const suppliers = useSuppliers();
  const [supplier, setSupplier] = useState("");
  const request = useQuery({ queryKey: ["purchase-requests", id], queryFn: () => api<PurchaseRequest>(`/purchase-requests/${id}/`) });
  const step = useMutation({
    mutationFn: ({ name, body }: { name: string; body?: object }) => api<PurchaseRequest>(`/purchase-requests/${id}/${name}/`, { method: "POST", body }),
    onSuccess: (r) => {
      client.setQueryData(["purchase-requests", id], r);
      client.invalidateQueries({ queryKey: ["purchase-requests"] });
      client.invalidateQueries({ queryKey: ["purchase-orders"] });
    },
  });
  if (request.isPending) return <Loading />;
  if (request.error) return <ErrorNotice error={request.error} />;
  const r = request.data;
  const warehouse = (warehouses.data ?? []).find((w) => w.id === r.warehouse);
  const can = (code: string) => canInWarehouse(me, code, warehouse);
  const actions: [string, string, boolean][] = [
    ["submit", "Submit", r.status === "draft" && can("purchasing.create")],
    ["approve", "Approve", r.status === "submitted" && can("purchasing.approve")],
    ["reject", "Reject", r.status === "submitted" && can("purchasing.approve")],
  ];
  return (
    <>
      <BackLink href="/erp/purchase-requests">Purchase requests</BackLink>
      <PageHeader
        title={`Purchase request ${r.number}`}
        description={`${r.warehouse_code}${r.note ? ` · ${r.note}` : ""}`}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge status={r.status} label={r.status_label} main />
            {actions
              .filter(([, , show]) => show)
              .map(([name, label]) => (
                <Button key={name} variant={name === "reject" ? "secondary" : "primary"} disabled={step.isPending} onClick={() => step.mutate({ name })}>
                  {label}
                </Button>
              ))}
          </div>
        }
      />
      <ErrorNotice error={step.error} />
      <Facts
        items={[
          ["Requested by", r.created_by_name],
          ["Requested", formatDateTime(r.created_at)],
          ["Decided by", r.decided_by_name],
          [
            "Purchase order",
            r.purchase_order ? (
              <Link className="text-blue hover:underline" href={`/erp/purchase-orders/${r.purchase_order}`}>
                {r.purchase_order_number}
              </Link>
            ) : null,
          ],
        ]}
      />
      <Card title="Items">
        <Table head={["SKU", "Item", "Quantity", "Note"]}>
          {r.lines.map((l) => (
            <tr key={l.id}>
              <Td className="font-mono text-xs">{l.sku}</Td>
              <Td>{l.item_name}</Td>
              <Td>
                {formatQuantity(l.quantity)} <span className="text-xs text-muted">{l.unit}</span>
              </Td>
              <Td>{l.note || "—"}</Td>
            </tr>
          ))}
        </Table>
      </Card>
      {r.status === "approved" && can("purchasing.create") ? (
        <div className="mt-6">
          <Card title="Create the purchase order">
            <div className="flex flex-wrap items-end gap-3">
              <Field label="Supplier" htmlFor="convert-supplier">
                <Select id="convert-supplier" value={supplier} onChange={(e) => setSupplier(e.target.value)}>
                  <option value="">Choose…</option>
                  {(suppliers.data ?? []).map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.code} · {s.name}
                    </option>
                  ))}
                </Select>
              </Field>
              <Button disabled={!supplier || step.isPending} onClick={() => step.mutate({ name: "convert", body: { supplier } })}>
                Create draft order
              </Button>
            </div>
            <p className="mt-2 text-xs text-muted">Pack units and last prices come from the supplier&apos;s item references when they exist.</p>
          </Card>
        </div>
      ) : null}
    </>
  );
}
