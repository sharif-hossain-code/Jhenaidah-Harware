"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useParams } from "next/navigation";

import { BackLink, Facts, StatusBadge } from "@/components/inventory/parts";
import { Button, Card, ErrorNotice, Loading, PageHeader, Table, Td } from "@/components/ui";
import { api } from "@/lib/api";
import { formatPrice, formatQuantity } from "@/lib/decimal";
import { useWarehouses, type Adjustment } from "@/lib/inventory";
import { canInWarehouse, formatDateTime } from "@/lib/permissions";
import { useMe } from "@/lib/session";

export default function AdjustmentPage() {
  const { id } = useParams<{ id: string }>();
  const { data: me } = useMe();
  const client = useQueryClient();
  const warehouses = useWarehouses();
  const adjustment = useQuery({ queryKey: ["stock-adjustments", id], queryFn: () => api<Adjustment>(`/stock-adjustments/${id}/`) });
  const step = useMutation({
    mutationFn: (name: string) => api<Adjustment>(`/stock-adjustments/${id}/${name}/`, { method: "POST" }),
    onSuccess: (a) => {
      client.setQueryData(["stock-adjustments", id], a);
      client.invalidateQueries({ queryKey: ["stock-adjustments"] });
    },
  });
  if (adjustment.isPending) return <Loading />;
  if (adjustment.error) return <ErrorNotice error={adjustment.error} />;
  const a = adjustment.data;
  const warehouse = (warehouses.data ?? []).find((w) => w.id === a.warehouse);
  const mine = a.created_by_name === (me ? me.first_name ? `${me.first_name} ${me.last_name}`.trim() : me.username : "");
  const actions: [string, string, boolean][] = [
    ["submit", "Submit for approval", a.status === "draft" && canInWarehouse(me, "inventory.adjust", warehouse)],
    ["approve", "Approve and post", a.status === "submitted" && canInWarehouse(me, "inventory.approve", warehouse)],
    ["reject", "Reject", a.status === "submitted" && canInWarehouse(me, "inventory.approve", warehouse)],
  ];
  const showCost = a.lines.some((l) => l.unit_cost !== undefined);
  return (
    <>
      <BackLink href="/erp/adjustments">Adjustments</BackLink>
      <PageHeader
        title={`Adjustment ${a.number}`}
        description={`${a.warehouse_code} · ${a.reason_label}${a.note ? ` · ${a.note}` : ""}`}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge status={a.status} label={a.status_label} main />
            {actions
              .filter(([, , show]) => show)
              .map(([name, label]) => (
                <Button key={name} variant={name === "reject" ? "secondary" : "primary"} disabled={step.isPending} onClick={() => step.mutate(name)}>
                  {label}
                </Button>
              ))}
          </div>
        }
      />
      {a.status === "submitted" && mine ? (
        <p className="mb-3 text-sm text-muted">You raised this adjustment, so another person must approve it.</p>
      ) : null}
      <ErrorNotice error={step.error} />
      <Facts
        items={[
          ["Raised by", a.created_by_name],
          ["Raised", formatDateTime(a.created_at)],
          ["Decided by", a.decided_by_name],
          ["Decided", a.decided_at ? formatDateTime(a.decided_at) : null],
        ]}
      />
      <Card title="Items">
        <Table head={["SKU", "Item", "Location", "Lot / serials", "Quantity", ...(showCost ? ["Unit cost"] : [])]}>
          {a.lines.map((l) => (
            <tr key={l.id}>
              <Td className="font-mono text-xs">{l.sku}</Td>
              <Td>{l.item_name}</Td>
              <Td className="font-mono text-xs">{l.location_code}</Td>
              <Td className="text-xs">{[l.lot_number, l.serials.join(", ")].filter(Boolean).join(" · ") || "—"}</Td>
              <Td className={Number(l.quantity) < 0 ? "text-danger" : ""}>
                {formatQuantity(l.quantity)} <span className="text-xs text-muted">{l.unit}</span>
              </Td>
              {showCost ? <Td>{l.unit_cost ? formatPrice(l.unit_cost) : "Average"}</Td> : null}
            </tr>
          ))}
        </Table>
      </Card>
    </>
  );
}
