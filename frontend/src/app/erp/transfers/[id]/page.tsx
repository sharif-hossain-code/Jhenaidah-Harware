"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useParams } from "next/navigation";
import { useState } from "react";

import { BackLink, Facts, StatusBadge } from "@/components/inventory/parts";
import { Button, Card, ErrorNotice, Field, Input, Loading, PageHeader, Select, Table, Td } from "@/components/ui";
import { api } from "@/lib/api";
import { formatPrice, formatQuantity, isDecimal } from "@/lib/decimal";
import { splitSerials, useLocations, useWarehouses, type Transfer } from "@/lib/inventory";
import { canInWarehouse, formatDateTime } from "@/lib/permissions";
import { useMe } from "@/lib/session";

export default function TransferPage() {
  const { id } = useParams<{ id: string }>();
  const { data: me } = useMe();
  const client = useQueryClient();
  const warehouses = useWarehouses();
  const transfer = useQuery({ queryKey: ["stock-transfers", id], queryFn: () => api<Transfer>(`/stock-transfers/${id}/`) });
  const step = useMutation({
    mutationFn: (name: string) => api<Transfer>(`/stock-transfers/${id}/${name}/`, { method: "POST" }),
    onSuccess: (t) => {
      client.setQueryData(["stock-transfers", id], t);
      client.invalidateQueries({ queryKey: ["stock-transfers"] });
    },
  });
  if (transfer.isPending) return <Loading />;
  if (transfer.error) return <ErrorNotice error={transfer.error} />;
  const t = transfer.data;
  const wh = (wid: string) => (warehouses.data ?? []).find((w) => w.id === wid);
  const can = (code: string, wid: string) => canInWarehouse(me, code, wh(wid));
  const actions: [string, string, boolean][] = [
    ["approve", "Approve", t.status === "draft" && can("inventory.approve", t.from_warehouse)],
    ["dispatch", "Dispatch", t.status === "approved" && can("inventory.transfer", t.from_warehouse)],
    ["cancel", "Cancel transfer", ["draft", "approved"].includes(t.status) && can("inventory.transfer", t.from_warehouse)],
  ];
  const receiving = ["dispatched", "partially_received"].includes(t.status) && can("inventory.receive", t.to_warehouse);
  const showCost = t.lines.some((l) => l.unit_cost !== undefined);
  return (
    <>
      <BackLink href="/erp/transfers">Transfers</BackLink>
      <PageHeader
        title={`Transfer ${t.number}`}
        description={`${t.from_warehouse_code} → ${t.to_warehouse_code}${t.note ? ` · ${t.note}` : ""}`}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge status={t.status} label={t.status_label} main />
            {actions
              .filter(([, , show]) => show)
              .map(([name, label]) => (
                <Button key={name} variant={name === "cancel" ? "secondary" : "primary"} disabled={step.isPending} onClick={() => step.mutate(name)}>
                  {label}
                </Button>
              ))}
          </div>
        }
      />
      <ErrorNotice error={step.error} />
      <Facts
        items={[
          ["Created by", t.created_by_name],
          ["Approved", t.approved_by_name ? `${t.approved_by_name}, ${formatDateTime(t.approved_at)}` : null],
          ["Dispatched", t.dispatched_by_name ? `${t.dispatched_by_name}, ${formatDateTime(t.dispatched_at)}` : null],
          ["Created", formatDateTime(t.created_at)],
        ]}
      />
      <Card title="Items">
        <Table head={["SKU", "Item", "From", "Lot / serials", "Quantity", "Dispatched", "Received", "In transit", ...(showCost ? ["Unit cost"] : [])]}>
          {t.lines.map((l) => (
            <tr key={l.id}>
              <Td className="font-mono text-xs">{l.sku}</Td>
              <Td>{l.item_name}</Td>
              <Td className="font-mono text-xs">{l.from_location_code}</Td>
              <Td className="text-xs">{[l.lot_number, l.serials.join(", ")].filter(Boolean).join(" · ") || "—"}</Td>
              <Td>
                {formatQuantity(l.quantity)} <span className="text-xs text-muted">{l.unit}</span>
              </Td>
              <Td>{formatQuantity(l.dispatched_quantity)}</Td>
              <Td>{formatQuantity(l.received_quantity)}</Td>
              <Td className={Number(l.in_transit) > 0 ? "font-medium" : ""}>{formatQuantity(l.in_transit)}</Td>
              {showCost ? <Td>{formatPrice(l.unit_cost)}</Td> : null}
            </tr>
          ))}
        </Table>
      </Card>
      {receiving ? <Receive transfer={t} /> : null}
    </>
  );
}

function Receive({ transfer }: { transfer: Transfer }) {
  const client = useQueryClient();
  const locations = useLocations(transfer.to_warehouse);
  const open = transfer.lines.filter((l) => Number(l.in_transit) > 0);
  const [quantities, setQuantities] = useState<Record<string, string>>(() =>
    Object.fromEntries(open.map((l) => [l.id, formatQuantity(l.in_transit)])),
  );
  const [serials, setSerials] = useState<Record<string, string>>({});
  const [location, setLocation] = useState("");
  const receive = useMutation({
    mutationFn: () =>
      api<Transfer>(`/stock-transfers/${transfer.id}/receive/`, {
        method: "POST",
        body: {
          location: location || null,
          lines: open
            .filter((l) => quantities[l.id] && Number(quantities[l.id]) > 0)
            .map((l) => ({ line: l.id, quantity: quantities[l.id], serials: splitSerials(serials[l.id] ?? "") })),
        },
      }),
    onSuccess: (t) => {
      client.setQueryData(["stock-transfers", transfer.id], t);
      client.invalidateQueries({ queryKey: ["stock-transfers"] });
    },
  });
  const valid = open.every((l) => !quantities[l.id] || isDecimal(quantities[l.id]));
  return (
    <div className="mt-6">
      <Card title={`Receive into ${transfer.to_warehouse_code}`}>
        <p className="mb-3 text-sm text-muted">Enter what arrived. Anything not received stays in transit and can be received later.</p>
        <div className="mb-3 max-w-xs">
          <Field label="Into location" htmlFor="rcv-location">
            <Select id="rcv-location" value={location} onChange={(e) => setLocation(e.target.value)}>
              <option value="">Default (MAIN)</option>
              {(locations.data ?? []).map((l) => (
                <option key={l.id} value={l.id}>
                  {l.code}
                </option>
              ))}
            </Select>
          </Field>
        </div>
        <Table head={["SKU", "In transit", "Received now", ""]}>
          {open.map((l) => (
            <tr key={l.id}>
              <Td className="font-mono text-xs">{l.sku}</Td>
              <Td>
                {formatQuantity(l.in_transit)} <span className="text-xs text-muted">{l.unit}</span>
              </Td>
              <Td>
                <Input
                  aria-label={`Received quantity for ${l.sku}`}
                  inputMode="decimal"
                  value={quantities[l.id] ?? ""}
                  onChange={(e) => setQuantities((q) => ({ ...q, [l.id]: e.target.value }))}
                />
              </Td>
              <Td>
                {l.tracking === "serial" ? (
                  <Input
                    aria-label={`Serial numbers received for ${l.sku}`}
                    placeholder="Serial numbers"
                    value={serials[l.id] ?? ""}
                    onChange={(e) => setSerials((s) => ({ ...s, [l.id]: e.target.value }))}
                  />
                ) : null}
              </Td>
            </tr>
          ))}
        </Table>
        <div className="mt-4">
          <Button disabled={!valid || receive.isPending} onClick={() => receive.mutate()}>
            Receive
          </Button>
        </div>
        <div className="mt-2">
          <ErrorNotice error={receive.error} />
        </div>
      </Card>
    </div>
  );
}
