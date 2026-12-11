"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState, type FormEvent } from "react";

import { ItemPicker, type PickedItem } from "@/components/catalog/item-picker";
import { Pager, usePageInRange } from "@/components/erp/pager";
import { Badge, Button, Card, EmptyState, ErrorNotice, Field, Input, Loading, PageHeader, Select, Table, Td } from "@/components/ui";
import { api, type Paginated } from "@/lib/api";
import { appliesTo, kindLabel, validity } from "@/lib/catalog";
import { formatPrice, formatQuantity, isDecimal } from "@/lib/decimal";
import { canOrganizationWide } from "@/lib/permissions";
import { useMe } from "@/lib/session";
import type { PriceList, PriceListLine } from "@/lib/types";
import { useUrlPage } from "@/lib/url-state";

export default function PriceListDetailPage() {
  const { id } = useParams<{ id: string }>();
  const { data: me } = useMe();
  const client = useQueryClient();
  const [page, setPage] = useUrlPage();
  const list = useQuery({ queryKey: ["price-lists", id], queryFn: () => api<PriceList>(`/price-lists/${id}/`) });
  const lines = useQuery({ placeholderData: keepPreviousData,
    queryKey: ["price-list-lines", id, page],
    queryFn: () => api<Paginated<PriceListLine>>("/price-list-lines/", { params: { price_list: id, page: String(page) } }),
  });
  usePageInRange(lines, page, setPage);
  const canManage = canOrganizationWide(me, "pricing.manage");
  const refresh = () => {
    client.invalidateQueries({ queryKey: ["price-list-lines", id] });
    client.invalidateQueries({ queryKey: ["price-lists"] });
  };
  const archive = useMutation({
    mutationFn: (active: boolean) => api(`/price-lists/${id}/${active ? "unarchive" : "archive"}/`, { method: "POST" }),
    onSuccess: refresh,
  });
  const remove = useMutation({ mutationFn: (lineId: string) => api(`/price-list-lines/${lineId}/`, { method: "DELETE" }), onSuccess: refresh });

  if (list.isPending) return <Loading />;
  if (list.error) return <ErrorNotice error={list.error} />;
  const l = list.data;
  return (
    <>
      <p className="mb-2 text-sm">
        <Link href="/erp/price-lists" className="text-blue hover:underline">
          ← Price lists
        </Link>
      </p>
      <PageHeader
        title={`${l.code} · ${l.name}`}
        description={`${kindLabel(l.kind)} · ${appliesTo(l)} · Valid: ${validity(l)} · Priority ${l.priority} · ${l.currency}`}
        actions={
          <div className="flex items-center gap-2">
            {l.is_active ? <Badge tone="success">Active</Badge> : <Badge>Archived</Badge>}
            {canManage ? (
              <Button variant="secondary" onClick={() => archive.mutate(!l.is_active)}>
                {l.is_active ? "Archive" : "Restore"}
              </Button>
            ) : null}
          </div>
        }
      />
      <ErrorNotice error={archive.error ?? remove.error} />
      {canManage ? <AddLine listId={id} onSaved={refresh} /> : null}
      <Card title="Prices">
        <p className="mb-3 text-sm text-muted">
          Each price is per one unit. A line with a minimum quantity applies when at least that many units are bought.
        </p>
        {lines.isPending ? (
          <Loading />
        ) : lines.error ? (
          <ErrorNotice error={lines.error} />
        ) : lines.data.results.length === 0 ? (
          <EmptyState>No prices in this list yet.</EmptyState>
        ) : (
          <>
            <Table stale={lines.isPlaceholderData} head={["SKU", "Item", "Unit", "From quantity", "Price (QAR)", ""]}>
              {lines.data.results.map((line) => (
                <tr key={line.id}>
                  <Td className="font-mono text-xs">{line.sku}</Td>
                  <Td>{line.product_name}</Td>
                  <Td>{line.unit_code}</Td>
                  <Td>{formatQuantity(line.min_quantity)}</Td>
                  <Td>{formatPrice(line.price)}</Td>
                  <Td className="text-right">
                    {canManage ? (
                      <Button variant="ghost" onClick={() => remove.mutate(line.id)}>
                        Remove
                      </Button>
                    ) : null}
                  </Td>
                </tr>
              ))}
            </Table>
            <Pager page={page} count={lines.data.count} onChange={setPage} />
          </>
        )}
      </Card>
    </>
  );
}

function AddLine({ listId, onSaved }: { listId: string; onSaved: () => void }) {
  const [item, setItem] = useState<PickedItem | null>(null);
  const [form, setForm] = useState({ unit: "", min_quantity: "0", price: "" });
  const [invalid, setInvalid] = useState("");
  const add = useMutation({
    mutationFn: () =>
      api("/price-list-lines/", {
        method: "POST",
        body: { price_list: listId, variant: item?.variant.id, unit: form.unit, min_quantity: form.min_quantity || "0", price: form.price },
      }),
    onSuccess: () => {
      setForm((f) => ({ ...f, min_quantity: "0", price: "" }));
      onSaved();
    },
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!item) return setInvalid("Find the item first.");
    if (!form.unit) return setInvalid("Choose a unit.");
    if (!isDecimal(form.price)) return setInvalid("Enter a price like 12.50.");
    if (form.min_quantity && !isDecimal(form.min_quantity)) return setInvalid("Enter a minimum quantity like 100.");
    setInvalid("");
    add.mutate();
  }

  return (
    <div className="mb-6">
      <Card title="Add a price">
        <div className="grid gap-4 lg:grid-cols-[2fr_3fr]">
          <ItemPicker
            id="line-item"
            onPick={(picked) => {
              setItem(picked);
              setForm((f) => ({ ...f, unit: picked?.scannedUnitId ?? picked?.units[0]?.id ?? "" }));
            }}
          />
          <form onSubmit={submit} className="grid gap-3 sm:grid-cols-[1fr_1fr_1fr_auto] sm:items-end" noValidate>
            <Field label="Unit" htmlFor="line-unit">
              <Select id="line-unit" value={form.unit} onChange={(e) => setForm((f) => ({ ...f, unit: e.target.value }))} disabled={!item}>
                {item?.units.map((u) => (
                  <option key={u.id} value={u.id}>
                    {u.code}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="From quantity" htmlFor="line-min">
              <Input id="line-min" inputMode="decimal" value={form.min_quantity} onChange={(e) => setForm((f) => ({ ...f, min_quantity: e.target.value }))} />
            </Field>
            <Field label="Price (QAR)" htmlFor="line-price">
              <Input id="line-price" inputMode="decimal" value={form.price} onChange={(e) => setForm((f) => ({ ...f, price: e.target.value }))} />
            </Field>
            <Button type="submit" disabled={add.isPending}>
              Add
            </Button>
            <div className="sm:col-span-4">
              {invalid ? (
                <p className="text-sm text-danger" role="alert">
                  {invalid}
                </p>
              ) : null}
              <ErrorNotice error={add.error} />
            </div>
          </form>
        </div>
      </Card>
    </div>
  );
}
