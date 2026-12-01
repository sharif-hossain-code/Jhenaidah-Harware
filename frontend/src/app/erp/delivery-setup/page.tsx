"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent, type ReactNode } from "react";

import { Button, Card, ErrorNotice, Field, Input, Loading, PageHeader, Select, Table, Td } from "@/components/ui";
import { api, type Paginated } from "@/lib/api";
import { useBranches } from "@/lib/catalog";
import { formatPrice, formatQuantity } from "@/lib/decimal";
import type { Driver, Vehicle, Zone } from "@/lib/delivery";
import { canAnywhere, canInBranch, canOrganizationWide } from "@/lib/permissions";
import { useMe } from "@/lib/session";

type Values = Record<string, string | boolean>;

/** A list with an add/edit form. Blank optional numbers are sent as null. */
function Editor<T extends { id: string; is_active: boolean }>({
  title,
  path,
  rows,
  head,
  cells,
  blank,
  toValues,
  fields,
  canEdit,
  nullable = [],
}: {
  title: string;
  path: string;
  rows: T[] | undefined;
  head: string[];
  cells: (row: T) => ReactNode[];
  blank: Values;
  toValues: (row: T) => Values;
  fields: (values: Values, set: (name: string, value: string | boolean) => void) => ReactNode;
  canEdit: (row: T | null) => boolean;
  nullable?: string[];
}) {
  const client = useQueryClient();
  const [editing, setEditing] = useState<T | "new" | null>(null);
  const [values, setValues] = useState<Values>(blank);
  const save = useMutation({
    mutationFn: (body: Values) =>
      editing && editing !== "new"
        ? api<T>(`${path}${editing.id}/`, { method: "PATCH", body })
        : api<T>(path, { method: "POST", body }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: [path] });
      setEditing(null);
    },
  });
  function submit(e: FormEvent) {
    e.preventDefault();
    const body: Values = {};
    for (const [k, v] of Object.entries(values)) body[k] = typeof v === "string" ? v.trim() : v;
    for (const k of nullable) if (body[k] === "") (body as Record<string, unknown>)[k] = null;
    save.mutate(body);
  }
  return (
    <Card
      title={title}
      actions={
        canEdit(null) && !editing ? (
          <Button
            variant="secondary"
            onClick={() => {
              setValues(blank);
              setEditing("new");
            }}
          >
            Add
          </Button>
        ) : null
      }
    >
      {editing ? (
        <form className="mb-4 space-y-3 rounded-md border border-border p-3" onSubmit={submit}>
          {save.error ? <ErrorNotice error={save.error} /> : null}
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">{fields(values, (name, value) => setValues({ ...values, [name]: value }))}</div>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={Boolean(values.is_active)} onChange={(e) => setValues({ ...values, is_active: e.target.checked })} />
            Active
          </label>
          <div className="flex gap-2">
            <Button type="submit" disabled={save.isPending}>
              Save
            </Button>
            <Button type="button" variant="secondary" onClick={() => setEditing(null)}>
              Back
            </Button>
          </div>
        </form>
      ) : null}
      {rows === undefined ? (
        <Loading />
      ) : rows.length === 0 ? (
        <p className="text-sm text-muted">None yet.</p>
      ) : (
        <Table head={[...head, "Active", ""]}>
          {rows.map((r) => (
            <tr key={r.id}>
              {cells(r).map((c, i) => (
                <Td key={i}>{c}</Td>
              ))}
              <Td>{r.is_active ? "Yes" : "No"}</Td>
              <Td>
                {canEdit(r) ? (
                  <button
                    type="button"
                    className="text-sm text-blue hover:underline"
                    onClick={() => {
                      setValues(toValues(r));
                      setEditing(r);
                    }}
                  >
                    Edit
                  </button>
                ) : null}
              </Td>
            </tr>
          ))}
        </Table>
      )}
    </Card>
  );
}

function text(values: Values, name: string): string {
  return String(values[name] ?? "");
}

export default function DeliverySetupPage() {
  const { data: me } = useMe();
  const branches = useBranches();
  const zones = useQuery({ queryKey: ["/delivery-zones/"], queryFn: () => api<Paginated<Zone>>("/delivery-zones/").then((p) => p.results) });
  const drivers = useQuery({ queryKey: ["/drivers/"], queryFn: () => api<Paginated<Driver>>("/drivers/").then((p) => p.results) });
  const vehicles = useQuery({ queryKey: ["/vehicles/"], queryFn: () => api<Paginated<Vehicle>>("/vehicles/").then((p) => p.results) });
  const managedBranches = (branches.data ?? []).filter((b) => canInBranch(me, "deliveries.manage", b.id));
  const branchSelect = (values: Values, set: (n: string, v: string) => void) => (
    <Field label="Branch" htmlFor="set-branch">
      <Select id="set-branch" value={text(values, "branch")} onChange={(e) => set("branch", e.target.value)} required>
        <option value="">Choose…</option>
        {managedBranches.map((b) => (
          <option key={b.id} value={b.id}>
            {b.code} · {b.name}
          </option>
        ))}
      </Select>
    </Field>
  );
  const input = (values: Values, set: (n: string, v: string) => void, name: string, label: string, props: Record<string, unknown> = {}) => (
    <Field key={name} label={label} htmlFor={`set-${name}`}>
      <Input id={`set-${name}`} value={text(values, name)} onChange={(e) => set(name, e.target.value)} {...props} />
    </Field>
  );
  const error = zones.error ?? drivers.error ?? vehicles.error;

  return (
    <>
      <PageHeader title="Delivery setup" description="Delivery zones and their charges apply to the whole online store. Drivers and vehicles belong to a branch." />
      {error ? <ErrorNotice error={error} /> : null}
      <div className="space-y-4">
        <Editor<Zone>
          title="Delivery zones"
          path="/delivery-zones/"
          rows={zones.data}
          head={["Code", "Name", "Areas", "Fee", "Free from", "Heavy load"]}
          cells={(z) => [
            <span key="c" className="font-mono text-xs">{z.code}</span>,
            <span key="n">
              {z.name}
              {z.name_ar ? <bdi className="block text-xs text-muted" lang="ar">{z.name_ar}</bdi> : null}
            </span>,
            z.areas || "—",
            formatPrice(z.base_fee),
            z.free_over ? formatPrice(z.free_over) : "—",
            z.heavy_over_kg ? `+${formatPrice(z.heavy_fee)} over ${formatQuantity(z.heavy_over_kg)} kg` : "—",
          ]}
          blank={{ code: "", name: "", name_ar: "", areas: "", areas_ar: "", base_fee: "0.00", free_over: "", heavy_over_kg: "", heavy_fee: "0.00", is_active: true }}
          toValues={(z) => ({ ...z, free_over: z.free_over ?? "", heavy_over_kg: z.heavy_over_kg ?? "", sort_order: String(z.sort_order) })}
          nullable={["free_over", "heavy_over_kg"]}
          canEdit={() => canOrganizationWide(me, "deliveries.manage")}
          fields={(v, set) => [
            input(v, set, "code", "Code", { required: true, maxLength: 20 }),
            input(v, set, "name", "Name", { required: true, maxLength: 100 }),
            input(v, set, "name_ar", "Name in Arabic", { dir: "rtl", lang: "ar", maxLength: 100 }),
            input(v, set, "areas", "Areas covered", { maxLength: 300 }),
            input(v, set, "areas_ar", "Areas in Arabic", { dir: "rtl", lang: "ar", maxLength: 300 }),
            input(v, set, "base_fee", "Delivery fee", { inputMode: "decimal", required: true }),
            input(v, set, "free_over", "Free from order subtotal", { inputMode: "decimal" }),
            input(v, set, "heavy_over_kg", "Heavy load above (kg)", { inputMode: "decimal" }),
            input(v, set, "heavy_fee", "Heavy-load fee", { inputMode: "decimal" }),
          ]}
        />
        <Editor<Driver>
          title="Drivers"
          path="/drivers/"
          rows={drivers.data}
          head={["Name", "Phone", "Licence", "Branch", "Login"]}
          cells={(d) => [d.name, d.phone, d.licence_number || "—", d.branch_code, d.username ?? "—"]}
          blank={{ name: "", phone: "", licence_number: "", branch: "", is_active: true }}
          toValues={(d) => ({ name: d.name, phone: d.phone, licence_number: d.licence_number, branch: d.branch, is_active: d.is_active })}
          canEdit={(d) => (d ? canInBranch(me, "deliveries.manage", d.branch) : canAnywhere(me, "deliveries.manage"))}
          fields={(v, set) => [
            input(v, set, "name", "Name", { required: true, maxLength: 100 }),
            input(v, set, "phone", "Mobile", { required: true, maxLength: 30, inputMode: "tel" }),
            input(v, set, "licence_number", "Licence number", { maxLength: 40 }),
            <div key="b">{branchSelect(v, set)}</div>,
          ]}
        />
        <Editor<Vehicle>
          title="Vehicles"
          path="/vehicles/"
          rows={vehicles.data}
          head={["Plate", "Type", "Capacity", "Branch"]}
          cells={(x) => [<span key="p" className="font-mono">{x.plate_number}</span>, x.kind_label, `${formatQuantity(x.capacity_kg)} kg`, x.branch_code]}
          blank={{ plate_number: "", kind: "van", capacity_kg: "", branch: "", is_active: true }}
          toValues={(x) => ({ plate_number: x.plate_number, kind: x.kind, capacity_kg: x.capacity_kg, branch: x.branch, is_active: x.is_active })}
          canEdit={(x) => (x ? canInBranch(me, "deliveries.manage", x.branch) : canAnywhere(me, "deliveries.manage"))}
          fields={(v, set) => [
            input(v, set, "plate_number", "Plate number", { required: true, maxLength: 20 }),
            <Field key="k" label="Type" htmlFor="set-kind">
              <Select id="set-kind" value={text(v, "kind")} onChange={(e) => set("kind", e.target.value)}>
                <option value="van">Van</option>
                <option value="pickup">Pickup truck</option>
                <option value="truck">Truck</option>
                <option value="flatbed">Flatbed lorry</option>
              </Select>
            </Field>,
            input(v, set, "capacity_kg", "Capacity (kg)", { required: true, inputMode: "decimal" }),
            <div key="b">{branchSelect(v, set)}</div>,
          ]}
        />
      </div>
    </>
  );
}
