"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import { Badge, Button, Card, EmptyState, ErrorNotice, Field, Input, Loading, PageHeader, Select, Table, Td } from "@/components/ui";
import { api } from "@/lib/api";
import { useBrands, useCategories, useUnits } from "@/lib/catalog";
import { canOrganizationWide } from "@/lib/permissions";
import { useMe } from "@/lib/session";
import type { UnitOfMeasure } from "@/lib/types";

const DIMENSIONS: UnitOfMeasure["dimension"][] = ["count", "length", "area", "volume", "weight"];

export default function CatalogSetupPage() {
  const { data: me } = useMe();
  const canManage = canOrganizationWide(me, "catalog.manage");
  return (
    <>
      <PageHeader title="Catalogue setup" description="Categories, brands and units of measure. Archive entries instead of deleting them." />
      <div className="grid gap-6 xl:grid-cols-2">
        <Categories canManage={canManage} />
        <div className="min-w-0 space-y-6">
          <Brands canManage={canManage} />
          <Units canManage={canManage} />
        </div>
      </div>
    </>
  );
}

function useToggle(path: string, key: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, active }: { id: string; active: boolean }) => api(`/${path}/${id}/${active ? "unarchive" : "archive"}/`, { method: "POST" }),
    onSuccess: () => client.invalidateQueries({ queryKey: [key] }),
  });
}

function Categories({ canManage }: { canManage: boolean }) {
  const client = useQueryClient();
  const categories = useCategories();
  const toggle = useToggle("categories", "categories");
  const [form, setForm] = useState({ name: "", name_ar: "", parent: "" });
  const create = useMutation({
    mutationFn: () => api("/categories/", { method: "POST", body: { ...form, parent: form.parent || null } }),
    onSuccess: () => {
      setForm({ name: "", name_ar: "", parent: "" });
      client.invalidateQueries({ queryKey: ["categories"] });
    },
  });
  const sorted = [...(categories.data ?? [])].sort((a, b) => a.path.localeCompare(b.path));
  return (
    <Card title="Categories">
      {categories.isPending ? (
        <Loading />
      ) : categories.error ? (
        <ErrorNotice error={categories.error} />
      ) : sorted.length === 0 ? (
        <EmptyState>No categories yet.</EmptyState>
      ) : (
        <Table head={["Category", "Arabic", "Status", ""]}>
          {sorted.map((c) => (
            <tr key={c.id}>
              <Td>
                <span style={{ paddingInlineStart: `${(c.path.split(" / ").length - 1) * 1.25}rem` }}>{c.name}</span>
              </Td>
              <Td>
                <span dir="rtl" lang="ar">
                  {c.name_ar}
                </span>
              </Td>
              <Td>{c.is_active ? <Badge tone="success">Active</Badge> : <Badge>Archived</Badge>}</Td>
              <Td className="text-right">
                {canManage ? (
                  <Button variant="ghost" onClick={() => toggle.mutate({ id: c.id, active: !c.is_active })}>
                    {c.is_active ? "Archive" : "Restore"}
                  </Button>
                ) : null}
              </Td>
            </tr>
          ))}
        </Table>
      )}
      {canManage ? (
        <form
          className="mt-4 grid gap-3 sm:grid-cols-[1fr_1fr_1fr_auto] sm:items-end"
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            if (form.name.trim()) create.mutate();
          }}
        >
          <Field label="Name" htmlFor="cat-name">
            <Input id="cat-name" value={form.name} onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))} />
          </Field>
          <Field label="Arabic name" htmlFor="cat-name-ar">
            <Input id="cat-name-ar" dir="rtl" lang="ar" value={form.name_ar} onChange={(e) => setForm((f) => ({ ...f, name_ar: e.target.value }))} />
          </Field>
          <Field label="Inside" htmlFor="cat-parent">
            <Select id="cat-parent" value={form.parent} onChange={(e) => setForm((f) => ({ ...f, parent: e.target.value }))}>
              <option value="">Top level</option>
              {sorted.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.path}
                </option>
              ))}
            </Select>
          </Field>
          <Button type="submit" disabled={create.isPending}>
            Add
          </Button>
          <div className="sm:col-span-4">
            <ErrorNotice error={create.error ?? toggle.error} />
          </div>
        </form>
      ) : null}
    </Card>
  );
}

function Brands({ canManage }: { canManage: boolean }) {
  const client = useQueryClient();
  const brands = useBrands();
  const toggle = useToggle("brands", "brands");
  const [name, setName] = useState("");
  const create = useMutation({
    mutationFn: () => api("/brands/", { method: "POST", body: { name } }),
    onSuccess: () => {
      setName("");
      client.invalidateQueries({ queryKey: ["brands"] });
    },
  });
  return (
    <Card title="Brands">
      {brands.isPending ? (
        <Loading />
      ) : brands.error ? (
        <ErrorNotice error={brands.error} />
      ) : (
        <ul className="flex flex-wrap gap-2">
          {brands.data.map((b) => (
            <li key={b.id} className="flex items-center gap-1 rounded-full border border-border px-3 py-1 text-sm">
              <span className={b.is_active ? "" : "text-muted line-through"}>{b.name}</span>
              {canManage ? (
                <button
                  type="button"
                  className="text-xs text-blue hover:underline"
                  onClick={() => toggle.mutate({ id: b.id, active: !b.is_active })}
                  aria-label={`${b.is_active ? "Archive" : "Restore"} ${b.name}`}
                >
                  {b.is_active ? "archive" : "restore"}
                </button>
              ) : null}
            </li>
          ))}
        </ul>
      )}
      {canManage ? (
        <form
          className="mt-4 flex gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (name.trim()) create.mutate();
          }}
        >
          <Input aria-label="New brand name" placeholder="New brand" value={name} onChange={(e) => setName(e.target.value)} />
          <Button type="submit" disabled={create.isPending}>
            Add
          </Button>
        </form>
      ) : null}
      <div className="mt-2">
        <ErrorNotice error={create.error ?? toggle.error} />
      </div>
    </Card>
  );
}

function Units({ canManage }: { canManage: boolean }) {
  const client = useQueryClient();
  const units = useUnits();
  const toggle = useToggle("units", "units");
  const [form, setForm] = useState({ code: "", name: "", dimension: "count", decimal_places: "0" });
  const create = useMutation({
    mutationFn: () => api("/units/", { method: "POST", body: { ...form, decimal_places: Number(form.decimal_places) } }),
    onSuccess: () => {
      setForm({ code: "", name: "", dimension: "count", decimal_places: "0" });
      client.invalidateQueries({ queryKey: ["units"] });
    },
  });
  return (
    <Card title="Units of measure">
      <p className="mb-3 text-sm text-muted">How many of a product&apos;s base units one pack holds is set on each product.</p>
      {units.isPending ? (
        <Loading />
      ) : units.error ? (
        <ErrorNotice error={units.error} />
      ) : (
        <Table head={["Code", "Name", "Measures", "Decimals", ""]}>
          {units.data.map((u) => (
            <tr key={u.id}>
              <Td className="font-mono">{u.code}</Td>
              <Td className={u.is_active ? "" : "text-muted line-through"}>{u.name}</Td>
              <Td>{u.dimension}</Td>
              <Td>{u.decimal_places}</Td>
              <Td className="text-right">
                {canManage ? (
                  <Button variant="ghost" onClick={() => toggle.mutate({ id: u.id, active: !u.is_active })}>
                    {u.is_active ? "Archive" : "Restore"}
                  </Button>
                ) : null}
              </Td>
            </tr>
          ))}
        </Table>
      )}
      {canManage ? (
        <form
          className="mt-4 grid gap-3 sm:grid-cols-[1fr_2fr_1fr_1fr_auto] sm:items-end"
          onSubmit={(e) => {
            e.preventDefault();
            if (form.code.trim() && form.name.trim()) create.mutate();
          }}
        >
          <Field label="Code" htmlFor="u-code">
            <Input id="u-code" value={form.code} onChange={(e) => setForm((f) => ({ ...f, code: e.target.value }))} />
          </Field>
          <Field label="Name" htmlFor="u-name">
            <Input id="u-name" value={form.name} onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))} />
          </Field>
          <Field label="Measures" htmlFor="u-dimension">
            <Select id="u-dimension" value={form.dimension} onChange={(e) => setForm((f) => ({ ...f, dimension: e.target.value }))}>
              {DIMENSIONS.map((d) => (
                <option key={d} value={d}>
                  {d}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Decimals" htmlFor="u-places">
            <Select id="u-places" value={form.decimal_places} onChange={(e) => setForm((f) => ({ ...f, decimal_places: e.target.value }))}>
              {[0, 1, 2, 3, 4].map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
            </Select>
          </Field>
          <Button type="submit" disabled={create.isPending}>
            Add
          </Button>
          <div className="sm:col-span-5">
            <ErrorNotice error={create.error ?? toggle.error} />
          </div>
        </form>
      ) : null}
    </Card>
  );
}
