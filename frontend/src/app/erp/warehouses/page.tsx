"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { Badge, Button, Card, EmptyState, ErrorNotice, Field, Input, Loading, PageHeader, Select, Table, Td } from "@/components/ui";
import { api, type Paginated } from "@/lib/api";
import { canAnywhere } from "@/lib/permissions";
import { useMe } from "@/lib/session";
import type { Branch, StockLocation, Warehouse } from "@/lib/types";

const schema = z.object({
  code: z.string().trim().min(1, "Required").max(20),
  name: z.string().trim().min(1, "Required").max(200),
  name_ar: z.string().trim().max(200),
  branch: z.string(),
  address: z.string().trim(),
  is_active: z.boolean(),
});
type Values = z.infer<typeof schema>;

export default function WarehousesPage() {
  const { data: me } = useMe();
  const [editing, setEditing] = useState<Warehouse | "new" | null>(null);
  const [selected, setSelected] = useState<Warehouse | null>(null);
  const warehouses = useQuery({ queryKey: ["warehouses"], queryFn: () => api<Paginated<Warehouse>>("/warehouses/") });
  const branches = useQuery({
    queryKey: ["branches"],
    queryFn: () => api<Paginated<Branch>>("/branches/"),
    enabled: canAnywhere(me, "branches.view"),
  });
  const branchName = (id: string | null) =>
    id ? (branches.data?.results.find((b) => b.id === id)?.name ?? "Branch") : "Central (no branch)";
  const canManage = canAnywhere(me, "warehouses.manage");

  return (
    <>
      <PageHeader
        title="Warehouses"
        description="Stock-holding sites and their locations (racks, bins, yards)."
        actions={canManage ? <Button onClick={() => setEditing("new")}>New warehouse</Button> : null}
      />
      {editing ? (
        <WarehouseForm
          warehouse={editing === "new" ? null : editing}
          branches={branches.data?.results ?? []}
          onDone={() => setEditing(null)}
        />
      ) : null}
      <Card>
        {warehouses.isPending ? (
          <Loading />
        ) : warehouses.error ? (
          <ErrorNotice error={warehouses.error} />
        ) : warehouses.data.results.length === 0 ? (
          <EmptyState>No warehouses you can see yet.</EmptyState>
        ) : (
          <Table head={["Code", "Name", "Branch", "Status", ""]}>
            {warehouses.data.results.map((w) => (
              <tr key={w.id} className={selected?.id === w.id ? "bg-blue/5" : undefined}>
                <Td className="font-mono">{w.code}</Td>
                <Td>{w.name}</Td>
                <Td>{branchName(w.branch)}</Td>
                <Td>{w.is_active ? <Badge tone="success">Active</Badge> : <Badge>Archived</Badge>}</Td>
                <Td className="whitespace-nowrap text-right">
                  <Button variant="ghost" onClick={() => setSelected(w)}>
                    Locations
                  </Button>
                  {canManage ? (
                    <Button variant="ghost" onClick={() => setEditing(w)}>
                      Edit
                    </Button>
                  ) : null}
                </Td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
      {selected ? (
        <div className="mt-6">
          <Locations warehouse={selected} canManage={canManage} />
        </div>
      ) : null}
    </>
  );
}

function WarehouseForm({ warehouse, branches, onDone }: { warehouse: Warehouse | null; branches: Branch[]; onDone: () => void }) {
  const client = useQueryClient();
  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: warehouse
      ? { ...warehouse, branch: warehouse.branch ?? "" }
      : { code: "", name: "", name_ar: "", branch: branches[0]?.id ?? "", address: "", is_active: true },
  });
  const save = useMutation({
    mutationFn: (values: Values) => {
      const body = { ...values, branch: values.branch || null };
      return warehouse
        ? api<Warehouse>(`/warehouses/${warehouse.id}/`, { method: "PATCH", body })
        : api<Warehouse>("/warehouses/", { method: "POST", body });
    },
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["warehouses"] });
      onDone();
    },
  });

  return (
    <div className="mb-6">
      <Card title={warehouse ? `Edit ${warehouse.code}` : "New warehouse"}>
        <form onSubmit={handleSubmit((v) => save.mutate(v))} className="grid gap-4 sm:grid-cols-2" noValidate>
          <div className="sm:col-span-2">
            <ErrorNotice error={save.error} />
          </div>
          <Field label="Code" htmlFor="code" error={errors.code?.message}>
            <Input id="code" {...register("code")} aria-invalid={!!errors.code} />
          </Field>
          <Field label="Name" htmlFor="name" error={errors.name?.message}>
            <Input id="name" {...register("name")} aria-invalid={!!errors.name} />
          </Field>
          <Field label="Arabic name" htmlFor="name_ar">
            <Input id="name_ar" dir="rtl" lang="ar" {...register("name_ar")} />
          </Field>
          <Field label="Branch" htmlFor="branch" hint="Central warehouses need organization-wide access.">
            <Select id="branch" {...register("branch")}>
              <option value="">Central (no branch)</option>
              {branches.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.code} · {b.name}
                </option>
              ))}
            </Select>
          </Field>
          <div className="sm:col-span-2">
            <Field label="Address" htmlFor="address">
              <Input id="address" {...register("address")} />
            </Field>
          </div>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" {...register("is_active")} /> Active
          </label>
          <div className="flex justify-end gap-2 sm:col-span-2">
            <Button type="button" variant="secondary" onClick={onDone}>
              Cancel
            </Button>
            <Button type="submit" disabled={save.isPending}>
              {save.isPending ? "Saving…" : "Save"}
            </Button>
          </div>
        </form>
      </Card>
    </div>
  );
}

function Locations({ warehouse, canManage }: { warehouse: Warehouse; canManage: boolean }) {
  const client = useQueryClient();
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const key = ["stock-locations", warehouse.id];
  const locations = useQuery({
    queryKey: key,
    queryFn: () => api<Paginated<StockLocation>>("/stock-locations/", { params: { warehouse: warehouse.id } }),
  });
  const add = useMutation({
    mutationFn: () =>
      api<StockLocation>("/stock-locations/", { method: "POST", body: { warehouse: warehouse.id, code, name: name || code } }),
    onSuccess: () => {
      setCode("");
      setName("");
      client.invalidateQueries({ queryKey: key });
    },
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    add.mutate();
  }

  return (
    <Card title={`Locations in ${warehouse.code}`}>
      {canManage ? (
        <form onSubmit={submit} className="mb-4 flex flex-wrap items-end gap-3">
          <Field label="Code" htmlFor="loc-code">
            <Input id="loc-code" required value={code} onChange={(e) => setCode(e.target.value)} className="w-32" />
          </Field>
          <Field label="Name" htmlFor="loc-name">
            <Input id="loc-name" value={name} onChange={(e) => setName(e.target.value)} className="w-56" />
          </Field>
          <Button type="submit" disabled={add.isPending}>
            Add location
          </Button>
          <div className="w-full">
            <ErrorNotice error={add.error} />
          </div>
        </form>
      ) : null}
      {locations.isPending ? (
        <Loading />
      ) : locations.error ? (
        <ErrorNotice error={locations.error} />
      ) : locations.data.results.length === 0 ? (
        <EmptyState>No locations yet.</EmptyState>
      ) : (
        <ul className="flex flex-wrap gap-2">
          {locations.data.results.map((l) => (
            <li key={l.id} className="rounded-md border border-border px-3 py-1.5 text-sm">
              <span className="font-mono">{l.code}</span> <span className="text-muted">{l.name}</span>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
