"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useParams } from "next/navigation";
import { useState } from "react";

import { BackLink, Facts, StatusBadge } from "@/components/inventory/parts";
import { Button, Card, ErrorNotice, Field, Input, Loading, PageHeader, Table, Td } from "@/components/ui";
import { api } from "@/lib/api";
import { formatQuantity, isDecimal } from "@/lib/decimal";
import type { PickList } from "@/lib/delivery";
import { canAnywhere, formatDateTime } from "@/lib/permissions";
import { useMe } from "@/lib/session";

export default function PickListPage() {
  const { id } = useParams<{ id: string }>();
  const { data: me } = useMe();
  const client = useQueryClient();
  const pickList = useQuery({ queryKey: ["pick-lists", id], queryFn: () => api<PickList>(`/pick-lists/${id}/`) });
  const [picked, setPicked] = useState<Record<string, string>>({});
  const [note, setNote] = useState("");
  const act = useMutation({
    mutationFn: ({ path, body }: { path: string; body: unknown }) => api<PickList>(`/pick-lists/${id}/${path}/`, { method: "POST", body }),
    onSuccess: (data) => {
      client.setQueryData(["pick-lists", id], data);
      void client.invalidateQueries({ queryKey: ["pick-lists"], exact: false });
      void client.invalidateQueries({ queryKey: ["delivery-dashboard"] });
    },
  });

  if (pickList.isPending) return <Loading />;
  if (pickList.error) return <ErrorNotice error={pickList.error} />;
  const p = pickList.data;
  const open = p.status === "open";
  const value = (lineId: string, quantity: string) => picked[lineId] ?? quantity;
  const invalid = p.lines.some((l) => {
    const v = value(l.id, l.quantity);
    return !isDecimal(v) || Number(v) > Number(l.quantity);
  });
  const canPick = canAnywhere(me, "deliveries.pick");

  return (
    <>
      <BackLink href="/erp/pick-lists">Pick lists</BackLink>
      <PageHeader title={`Pick list ${p.number}`} actions={<StatusBadge main status={p.status} label={p.status_label} />} />
      <div className="space-y-4">
        <Card>
          <Facts
            items={[
              ["Order", p.order_number],
              ["Customer", <bdi key="c">{p.contact_name}</bdi>],
              ["Warehouse", p.warehouse_code],
              ["Created", `${formatDateTime(p.created_at)} by ${p.created_by ?? "—"}`],
              ["Picked", p.picked_at ? `${formatDateTime(p.picked_at)} by ${p.picked_by ?? "—"}` : "—"],
              ...(p.note ? ([["Note", p.note]] as [string, string][]) : []),
            ]}
          />
        </Card>
        <Card title="Pick in location order">
          {act.error ? <ErrorNotice error={act.error} /> : null}
          <Table head={["Location", "SKU", "Item", "Lot", "To pick", open ? "Picked" : "Picked"]}>
            {p.lines.map((l) => (
              <tr key={l.id}>
                <Td className="font-mono text-xs">{l.location_code}</Td>
                <Td className="font-mono text-xs">{l.sku}</Td>
                <Td>{l.name}</Td>
                <Td>{l.lot_number ?? "—"}</Td>
                <Td>
                  {formatQuantity(l.quantity)} {l.base_unit}
                </Td>
                <Td>
                  {open && canPick ? (
                    <Input
                      aria-label={`Picked ${l.sku} at ${l.location_code}`}
                      inputMode="decimal"
                      className="w-28"
                      value={value(l.id, l.quantity)}
                      onChange={(e) => setPicked({ ...picked, [l.id]: e.target.value })}
                    />
                  ) : (
                    `${formatQuantity(l.picked_quantity)} ${l.base_unit}`
                  )}
                </Td>
              </tr>
            ))}
          </Table>
          {open && canPick ? (
            <form
              className="mt-4 space-y-3"
              onSubmit={(e) => {
                e.preventDefault();
                const body = Object.fromEntries(p.lines.map((l) => [l.id, value(l.id, l.quantity)]));
                act.mutate({ path: "confirm", body: { picked: body, note: note.trim() } });
              }}
            >
              <p className="text-sm text-muted">Enter less than listed if some items could not be found. The rest stays reserved for a later pick.</p>
              <Field label="Note" htmlFor="pick-note">
                <Input id="pick-note" value={note} maxLength={300} onChange={(e) => setNote(e.target.value)} />
              </Field>
              <div className="flex flex-wrap gap-2">
                <Button type="submit" disabled={act.isPending || invalid}>
                  Confirm picked
                </Button>
                <Button type="button" variant="secondary" disabled={act.isPending} onClick={() => act.mutate({ path: "cancel", body: { reason: note.trim() } })}>
                  Cancel pick list
                </Button>
              </div>
            </form>
          ) : null}
        </Card>
      </div>
    </>
  );
}
