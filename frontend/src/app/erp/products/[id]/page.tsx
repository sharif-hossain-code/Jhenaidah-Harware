"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState, type FormEvent, type ReactNode } from "react";

import { Badge, Button, Card, EmptyState, ErrorNotice, Field, Input, Loading, PageHeader, Select, Table, Td } from "@/components/ui";
import { api, type Paginated } from "@/lib/api";
import { PRODUCT_TYPES, useBrands, useCategories, useUnits } from "@/lib/catalog";
import { formatPrice, formatQuantity, isDecimal } from "@/lib/decimal";
import { canAnywhere, canOrganizationWide } from "@/lib/permissions";
import { useMe } from "@/lib/session";
import type { ProductDetail, Supplier, SupplierProduct, Variant } from "@/lib/types";

export default function ProductDetailPage() {
  const { id } = useParams<{ id: string }>();
  const { data: me } = useMe();
  const client = useQueryClient();
  const product = useQuery({ queryKey: ["products", id], queryFn: () => api<ProductDetail>(`/products/${id}/`) });
  const canUpdate = canOrganizationWide(me, "products.update");
  const canArchive = canOrganizationWide(me, "products.archive");
  const archive = useMutation({
    mutationFn: (active: boolean) => api(`/products/${id}/${active ? "unarchive" : "archive"}/`, { method: "POST" }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["products"] }),
  });

  if (product.isPending) return <Loading />;
  if (product.error) return <ErrorNotice error={product.error} />;
  const p = product.data;
  const refresh = () => client.invalidateQueries({ queryKey: ["products", id] });

  return (
    <>
      <p className="mb-2 text-sm">
        <Link href="/erp/products" className="text-blue hover:underline">
          ← Products
        </Link>
      </p>
      <PageHeader
        title={p.name}
        description={[p.category_path, p.brand_name, `Base unit: ${p.base_unit_code}`].filter(Boolean).join(" · ")}
        actions={
          <div className="flex items-center gap-2">
            {p.is_active ? <Badge tone="success">Active</Badge> : <Badge>Archived</Badge>}
            {canArchive ? (
              <Button variant="secondary" disabled={archive.isPending} onClick={() => archive.mutate(!p.is_active)}>
                {p.is_active ? "Archive" : "Restore"}
              </Button>
            ) : null}
          </div>
        }
      />
      <ErrorNotice error={archive.error} />
      <div className="grid gap-6 xl:grid-cols-2">
        <Details product={p} canUpdate={canUpdate} onSaved={refresh} />
        <Conversions product={p} canUpdate={canUpdate} onSaved={refresh} />
        <div className="min-w-0 xl:col-span-2">
          <Variants product={p} canUpdate={canUpdate} canCreate={canUpdate} onSaved={refresh} />
        </div>
        <Specifications product={p} canUpdate={canUpdate} onSaved={refresh} />
        <Media product={p} canUpdate={canUpdate} onSaved={refresh} />
        {canAnywhere(me, "suppliers.view") ? (
          <div className="min-w-0 xl:col-span-2">
            <SupplierRefs product={p} canManage={canOrganizationWide(me, "suppliers.manage")} />
          </div>
        ) : null}
      </div>
    </>
  );
}

type SectionProps = { product: ProductDetail; canUpdate: boolean; onSaved: () => void };

function Details({ product, canUpdate, onSaved }: SectionProps) {
  const categories = useCategories();
  const brands = useBrands();
  const [form, setForm] = useState({
    name: product.name,
    name_ar: product.name_ar,
    description: product.description,
    category: product.category ?? "",
    brand: product.brand ?? "",
    product_type: product.product_type,
    warranty_months: String(product.warranty_months),
    slug: product.slug,
  });
  const [sellOnline, setSellOnline] = useState(product.sell_online);
  const [saved, setSaved] = useState(false);
  const save = useMutation({
    mutationFn: () =>
      api(`/products/${product.id}/`, {
        method: "PATCH",
        body: {
          ...form,
          category: form.category || null,
          brand: form.brand || null,
          warranty_months: Number(form.warranty_months) || 0,
          sell_online: sellOnline,
        },
      }),
    onSuccess: () => {
      setSaved(true);
      onSaved();
    },
  });
  const set = (key: keyof typeof form) => (e: { target: { value: string } }) => {
    setSaved(false);
    setForm((f) => ({ ...f, [key]: e.target.value }));
  };
  return (
    <Card title="Details">
      <form
        className="grid gap-4 sm:grid-cols-2"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        <div className="sm:col-span-2">
          <ErrorNotice error={save.error} />
        </div>
        <Field label="Name" htmlFor="d-name">
          <Input id="d-name" value={form.name} onChange={set("name")} disabled={!canUpdate} />
        </Field>
        <Field label="Arabic name" htmlFor="d-name-ar">
          <Input id="d-name-ar" dir="rtl" lang="ar" value={form.name_ar} onChange={set("name_ar")} disabled={!canUpdate} />
        </Field>
        <Field label="Category" htmlFor="d-category">
          <Select id="d-category" value={form.category} onChange={set("category")} disabled={!canUpdate}>
            <option value="">None</option>
            {categories.data?.map((c) => (
              <option key={c.id} value={c.id}>
                {c.path}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Brand" htmlFor="d-brand">
          <Select id="d-brand" value={form.brand} onChange={set("brand")} disabled={!canUpdate}>
            <option value="">None</option>
            {brands.data?.map((b) => (
              <option key={b.id} value={b.id}>
                {b.name}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Type" htmlFor="d-type">
          <Select id="d-type" value={form.product_type} onChange={set("product_type")} disabled={!canUpdate}>
            {PRODUCT_TYPES.map((t) => (
              <option key={t.value} value={t.value}>
                {t.label}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Warranty (months)" htmlFor="d-warranty">
          <Input id="d-warranty" inputMode="numeric" value={form.warranty_months} onChange={set("warranty_months")} disabled={!canUpdate} />
        </Field>
        <Field label="Web address (slug)" htmlFor="d-slug" hint="Letters, numbers and dashes. Leave empty to make one from the name.">
          <Input id="d-slug" value={form.slug} onChange={set("slug")} disabled={!canUpdate} />
        </Field>
        <label className="flex items-center gap-2 self-end pb-2 text-sm font-medium">
          <input
            type="checkbox"
            checked={sellOnline}
            onChange={(e) => {
              setSaved(false);
              setSellOnline(e.target.checked);
            }}
            disabled={!canUpdate}
          />
          Sell in the online store
        </label>
        <div className="sm:col-span-2">
          <Field label="Description" htmlFor="d-description">
            <textarea
              id="d-description"
              className="min-h-20 w-full rounded-md border border-border bg-surface px-3 py-2 text-sm"
              value={form.description}
              onChange={set("description")}
              disabled={!canUpdate}
            />
          </Field>
        </div>
        {canUpdate ? (
          <div className="flex items-center justify-end gap-3 sm:col-span-2">
            {saved ? <span className="text-sm text-success">Saved</span> : null}
            <Button type="submit" disabled={save.isPending}>
              Save details
            </Button>
          </div>
        ) : null}
      </form>
    </Card>
  );
}

function Conversions({ product, canUpdate, onSaved }: SectionProps) {
  const units = useUnits();
  const [form, setForm] = useState({ unit: "", factor: "", can_sell: true, can_purchase: true });
  const [invalid, setInvalid] = useState("");
  const add = useMutation({
    mutationFn: () => api("/unit-conversions/", { method: "POST", body: { product: product.id, ...form } }),
    onSuccess: () => {
      setForm({ unit: "", factor: "", can_sell: true, can_purchase: true });
      onSaved();
    },
  });
  const toggle = useMutation({
    mutationFn: ({ id, is_active }: { id: string; is_active: boolean }) =>
      api(`/unit-conversions/${id}/`, { method: "PATCH", body: { is_active } }),
    onSuccess: onSaved,
  });
  const used = new Set([product.base_unit, ...product.conversions.filter((c) => c.is_active).map((c) => c.unit)]);

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!form.unit) return setInvalid("Choose a unit.");
    if (!isDecimal(form.factor, 6) || Number(form.factor) <= 0) return setInvalid("Enter how many base units one of these holds, e.g. 1.44.");
    setInvalid("");
    add.mutate();
  }

  return (
    <Card title="Units and conversions">
      <p className="mb-3 text-sm text-muted">
        Stock is counted in <strong>{product.base_unit_code}</strong>. A conversion is fixed once saved: to change a pack size,
        deactivate it and add a new one, so past documents keep their quantities.
      </p>
      <ErrorNotice error={toggle.error} />
      {product.conversions.length === 0 ? (
        <EmptyState>Only the base unit is used.</EmptyState>
      ) : (
        <Table head={["Conversion", "Sell", "Buy", "Status", ""]}>
          {product.conversions.map((c) => (
            <tr key={c.id}>
              <Td>
                1 {c.unit_code} = {formatQuantity(c.factor)} {c.base_unit_code}
              </Td>
              <Td>{c.can_sell ? "Yes" : "No"}</Td>
              <Td>{c.can_purchase ? "Yes" : "No"}</Td>
              <Td>{c.is_active ? <Badge tone="success">Active</Badge> : <Badge>Inactive</Badge>}</Td>
              <Td className="text-right">
                {canUpdate ? (
                  <Button variant="ghost" onClick={() => toggle.mutate({ id: c.id, is_active: !c.is_active })}>
                    {c.is_active ? "Deactivate" : "Activate"}
                  </Button>
                ) : null}
              </Td>
            </tr>
          ))}
        </Table>
      )}
      {canUpdate ? (
        <form onSubmit={submit} className="mt-4 grid gap-3 sm:grid-cols-[1fr_1fr_auto] sm:items-end" noValidate>
          <Field label="Unit" htmlFor="c-unit">
            <Select id="c-unit" value={form.unit} onChange={(e) => setForm((f) => ({ ...f, unit: e.target.value }))}>
              <option value="">Choose…</option>
              {units.data?.filter((u) => u.is_active && !used.has(u.id)).map((u) => (
                <option key={u.id} value={u.id}>
                  {u.code} · {u.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label={`${product.base_unit_code} per unit`} htmlFor="c-factor">
            <Input id="c-factor" inputMode="decimal" value={form.factor} onChange={(e) => setForm((f) => ({ ...f, factor: e.target.value }))} />
          </Field>
          <Button type="submit" disabled={add.isPending}>
            Add unit
          </Button>
          <div className="flex gap-4 text-sm sm:col-span-3">
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={form.can_sell} onChange={(e) => setForm((f) => ({ ...f, can_sell: e.target.checked }))} /> Can sell
            </label>
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={form.can_purchase} onChange={(e) => setForm((f) => ({ ...f, can_purchase: e.target.checked }))} /> Can buy
            </label>
          </div>
          <div className="sm:col-span-3">
            {invalid ? <p className="text-sm text-danger" role="alert">{invalid}</p> : null}
            <ErrorNotice error={add.error} />
          </div>
        </form>
      ) : null}
    </Card>
  );
}

function Variants({ product, canUpdate, canCreate, onSaved }: SectionProps & { canCreate: boolean }) {
  const [editing, setEditing] = useState<Variant | "new" | null>(null);
  const showCost = product.variants.some((v) => "standard_cost" in v);
  return (
    <Card title="Variants, prices and barcodes" actions={canCreate ? <Button variant="secondary" onClick={() => setEditing("new")}>Add variant</Button> : null}>
      <p className="mb-3 text-sm text-muted">Reference prices are in QAR per {product.base_unit_code}. Price lists override them.</p>
      {editing ? (
        <VariantForm product={product} variant={editing === "new" ? null : editing} onDone={() => { setEditing(null); onSaved(); }} onCancel={() => setEditing(null)} />
      ) : null}
      <Table head={["SKU", "Options", "Retail", "Wholesale", "Minimum", ...(showCost ? ["Cost"] : []), "Barcodes", "Status", ""]}>
        {product.variants.map((v) => (
          <tr key={v.id}>
            <Td className="whitespace-nowrap font-mono text-xs">{v.sku}</Td>
            <Td>{Object.entries(v.attributes).map(([k, val]) => `${k}: ${val}`).join(", ") || "—"}</Td>
            <Td>{formatPrice(v.retail_price)}</Td>
            <Td>{formatPrice(v.wholesale_price)}</Td>
            <Td>{formatPrice(v.minimum_price)}</Td>
            {showCost ? <Td>{formatPrice(v.standard_cost)}</Td> : null}
            <Td>
              <Barcodes product={product} variant={v} canUpdate={canUpdate} onSaved={onSaved} />
            </Td>
            <Td>{v.is_active ? <Badge tone="success">Active</Badge> : <Badge>Archived</Badge>}</Td>
            <Td className="text-right">
              {canUpdate ? (
                <Button variant="ghost" onClick={() => setEditing(v)}>
                  Edit
                </Button>
              ) : null}
            </Td>
          </tr>
        ))}
      </Table>
    </Card>
  );
}

const PRICE_FIELDS = [
  ["retail_price", "Retail"],
  ["wholesale_price", "Wholesale"],
  ["minimum_price", "Minimum"],
  ["purchase_price", "Purchase price"],
  ["standard_cost", "Standard cost"],
] as const;

function VariantForm({ product, variant, onDone, onCancel }: { product: ProductDetail; variant: Variant | null; onDone: () => void; onCancel: () => void }) {
  const showCost = product.variants.some((v) => "standard_cost" in v);
  const fields = PRICE_FIELDS.filter(([key]) => showCost || (key !== "purchase_price" && key !== "standard_cost"));
  const [form, setForm] = useState<Record<string, string>>(() => ({
    sku: variant?.sku ?? "",
    attributes: Object.entries(variant?.attributes ?? {}).map(([k, v]) => `${k}=${v}`).join("; "),
    ...Object.fromEntries(fields.map(([key]) => [key, (variant?.[key] as string | null | undefined) ?? ""])),
  }));
  const [invalid, setInvalid] = useState("");
  const save = useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      variant ? api(`/variants/${variant.id}/`, { method: "PATCH", body }) : api("/variants/", { method: "POST", body: { ...body, product: product.id } }),
    onSuccess: onDone,
  });
  const archive = useMutation({
    mutationFn: () => api(`/variants/${variant?.id}/${variant?.is_active ? "archive" : "unarchive"}/`, { method: "POST" }),
    onSuccess: onDone,
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    const attributes: Record<string, string> = {};
    for (const part of form.attributes.split(";")) {
      if (!part.trim()) continue;
      const [k, ...rest] = part.split("=");
      if (!rest.length) return setInvalid("Write options as name=value; name=value");
      attributes[k.trim()] = rest.join("=").trim();
    }
    for (const [key, label] of fields) {
      if (form[key] && !isDecimal(form[key])) return setInvalid(`${label}: enter an amount like 12.50`);
    }
    setInvalid("");
    save.mutate({
      sku: form.sku,
      attributes,
      ...Object.fromEntries(fields.map(([key]) => [key, form[key] || null])),
    });
  }

  return (
    <form onSubmit={submit} className="mb-4 grid gap-3 rounded-md border border-border p-4 sm:grid-cols-2 lg:grid-cols-4" noValidate>
      <Field label="SKU" htmlFor="v-sku">
        <Input id="v-sku" className="font-mono" value={form.sku} onChange={(e) => setForm((f) => ({ ...f, sku: e.target.value }))} />
      </Field>
      <div className="sm:col-span-1 lg:col-span-3">
        <Field label="Options" htmlFor="v-attrs" hint="For example colour=Beige; size=60x60">
          <Input id="v-attrs" value={form.attributes} onChange={(e) => setForm((f) => ({ ...f, attributes: e.target.value }))} />
        </Field>
      </div>
      {fields.map(([key, label]) => (
        <Field key={key} label={`${label} (QAR)`} htmlFor={`v-${key}`}>
          <Input id={`v-${key}`} inputMode="decimal" value={form[key]} onChange={(e) => setForm((f) => ({ ...f, [key]: e.target.value }))} />
        </Field>
      ))}
      <div className="sm:col-span-2 lg:col-span-4">
        {invalid ? <p className="text-sm text-danger" role="alert">{invalid}</p> : null}
        <ErrorNotice error={save.error ?? archive.error} />
      </div>
      <div className="flex flex-wrap justify-end gap-2 sm:col-span-2 lg:col-span-4">
        {variant ? (
          <Button type="button" variant="secondary" onClick={() => archive.mutate()}>
            {variant.is_active ? "Archive variant" : "Restore variant"}
          </Button>
        ) : null}
        <Button type="button" variant="secondary" onClick={onCancel}>
          Cancel
        </Button>
        <Button type="submit" disabled={save.isPending}>
          {variant ? "Save variant" : "Add variant"}
        </Button>
      </div>
    </form>
  );
}

function Barcodes({ product, variant, canUpdate, onSaved }: { product: ProductDetail; variant: Variant; canUpdate: boolean; onSaved: () => void }) {
  const [code, setCode] = useState("");
  const [unit, setUnit] = useState("");
  const add = useMutation({
    mutationFn: () => api("/barcodes/", { method: "POST", body: { variant: variant.id, code, unit: unit || null } }),
    onSuccess: () => {
      setCode("");
      onSaved();
    },
  });
  const remove = useMutation({ mutationFn: (id: string) => api(`/barcodes/${id}/`, { method: "DELETE" }), onSuccess: onSaved });
  const packUnits = product.conversions.filter((c) => c.is_active);
  return (
    <div className="space-y-1">
      {variant.barcodes.map((b) => (
        <div key={b.id} className="flex items-center gap-2">
          <span className="font-mono text-xs">{b.code}</span>
          {b.unit_code ? <Badge tone="info">{b.unit_code}</Badge> : null}
          {canUpdate ? (
            <button type="button" className="text-xs text-danger hover:underline" onClick={() => remove.mutate(b.id)} aria-label={`Remove barcode ${b.code}`}>
              Remove
            </button>
          ) : null}
        </div>
      ))}
      {canUpdate ? (
        <form
          className="flex gap-1"
          onSubmit={(e) => {
            e.preventDefault();
            if (code.trim()) add.mutate();
          }}
        >
          <Input aria-label={`New barcode for ${variant.sku}`} className="h-8 w-32 py-1 font-mono text-xs" value={code} onChange={(e) => setCode(e.target.value)} placeholder="Scan or type" />
          {packUnits.length ? (
            <Select aria-label="Barcode unit" className="h-8 w-20 py-1 text-xs" value={unit} onChange={(e) => setUnit(e.target.value)}>
              <option value="">{product.base_unit_code}</option>
              {packUnits.map((c) => (
                <option key={c.unit} value={c.unit}>
                  {c.unit_code}
                </option>
              ))}
            </Select>
          ) : null}
          <Button type="submit" variant="ghost" className="py-1 text-xs">
            Add
          </Button>
        </form>
      ) : null}
      <ErrorNotice error={add.error ?? remove.error} />
    </div>
  );
}

function SimpleList({ title, empty, rows, form }: { title: string; empty: string; rows: ReactNode[]; form: ReactNode }) {
  return (
    <Card title={title}>
      {rows.length ? <ul className="divide-y divide-border text-sm">{rows}</ul> : <EmptyState>{empty}</EmptyState>}
      {form}
    </Card>
  );
}

function Specifications({ product, canUpdate, onSaved }: SectionProps) {
  const [form, setForm] = useState({ name: "", value: "" });
  const add = useMutation({
    mutationFn: () => api("/product-specifications/", { method: "POST", body: { product: product.id, ...form, sort_order: product.specifications.length } }),
    onSuccess: () => {
      setForm({ name: "", value: "" });
      onSaved();
    },
  });
  const remove = useMutation({ mutationFn: (id: string) => api(`/product-specifications/${id}/`, { method: "DELETE" }), onSuccess: onSaved });
  return (
    <SimpleList
      title="Specifications"
      empty="No specifications yet."
      rows={product.specifications.map((s) => (
        <li key={s.id} className="flex justify-between gap-3 py-2">
          <span className="text-muted">{s.name}</span>
          <span className="flex gap-3">
            {s.value}
            {canUpdate ? (
              <button type="button" className="text-xs text-danger hover:underline" onClick={() => remove.mutate(s.id)}>
                Remove
              </button>
            ) : null}
          </span>
        </li>
      ))}
      form={
        canUpdate ? (
          <form
            className="mt-3 grid gap-2 sm:grid-cols-[1fr_1fr_auto]"
            onSubmit={(e) => {
              e.preventDefault();
              if (form.name && form.value) add.mutate();
            }}
          >
            <Input aria-label="Specification name" placeholder="e.g. Thickness" value={form.name} onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))} />
            <Input aria-label="Specification value" placeholder="e.g. 9 mm" value={form.value} onChange={(e) => setForm((f) => ({ ...f, value: e.target.value }))} />
            <Button type="submit" variant="secondary">
              Add
            </Button>
            <div className="sm:col-span-3">
              <ErrorNotice error={add.error} />
            </div>
          </form>
        ) : null
      }
    />
  );
}

function Media({ product, canUpdate, onSaved }: SectionProps) {
  const [form, setForm] = useState({ kind: "image", url: "", title: "" });
  const add = useMutation({
    mutationFn: () => api("/product-media/", { method: "POST", body: { product: product.id, ...form, alt_text: form.title } }),
    onSuccess: () => {
      setForm({ kind: "image", url: "", title: "" });
      onSaved();
    },
  });
  const remove = useMutation({ mutationFn: (id: string) => api(`/product-media/${id}/`, { method: "DELETE" }), onSuccess: onSaved });
  return (
    <SimpleList
      title="Images and documents"
      empty="No images or documents yet."
      rows={product.media.map((m) => (
        <li key={m.id} className="flex items-center justify-between gap-3 py-2">
          <span className="flex min-w-0 items-center gap-2">
            <Badge tone="info">{m.kind}</Badge>
            <a href={m.url} target="_blank" rel="noopener noreferrer" className="truncate text-blue hover:underline">
              {m.title || m.url}
            </a>
          </span>
          {canUpdate ? (
            <button type="button" className="text-xs text-danger hover:underline" onClick={() => remove.mutate(m.id)}>
              Remove
            </button>
          ) : null}
        </li>
      ))}
      form={
        canUpdate ? (
          <form
            className="mt-3 grid gap-2 sm:grid-cols-[auto_2fr_1fr_auto]"
            onSubmit={(e) => {
              e.preventDefault();
              if (form.url) add.mutate();
            }}
          >
            <Select aria-label="Kind" value={form.kind} onChange={(e) => setForm((f) => ({ ...f, kind: e.target.value }))}>
              <option value="image">Image</option>
              <option value="document">Document</option>
            </Select>
            <Input aria-label="Address (https://…)" placeholder="https://…" value={form.url} onChange={(e) => setForm((f) => ({ ...f, url: e.target.value }))} />
            <Input aria-label="Title" placeholder="Title" value={form.title} onChange={(e) => setForm((f) => ({ ...f, title: e.target.value }))} />
            <Button type="submit" variant="secondary">
              Add
            </Button>
            <div className="sm:col-span-4">
              <ErrorNotice error={add.error} />
            </div>
          </form>
        ) : null
      }
    />
  );
}

function SupplierRefs({ product, canManage }: { product: ProductDetail; canManage: boolean }) {
  const client = useQueryClient();
  const refs = useQuery({
    queryKey: ["supplier-products", product.id],
    queryFn: () => api<Paginated<SupplierProduct>>("/supplier-products/", { params: { product: product.id } }),
  });
  const suppliers = useQuery({
    queryKey: ["suppliers", "active"],
    queryFn: () => api<Paginated<Supplier>>("/suppliers/", { params: { is_active: "true" } }),
    enabled: canManage,
  });
  const [form, setForm] = useState({ supplier: "", variant: product.variants[0]?.id ?? "", supplier_sku: "", purchase_unit: "", last_cost: "", lead_time_days: "" });
  const add = useMutation({
    mutationFn: () =>
      api("/supplier-products/", {
        method: "POST",
        body: {
          ...form,
          purchase_unit: form.purchase_unit || null,
          last_cost: form.last_cost || null,
          lead_time_days: form.lead_time_days ? Number(form.lead_time_days) : null,
        },
      }),
    onSuccess: () => {
      setForm((f) => ({ ...f, supplier: "", supplier_sku: "", last_cost: "", lead_time_days: "" }));
      client.invalidateQueries({ queryKey: ["supplier-products", product.id] });
    },
  });
  const remove = useMutation({
    mutationFn: (id: string) => api(`/supplier-products/${id}/`, { method: "DELETE" }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["supplier-products", product.id] }),
  });
  const set = (key: keyof typeof form) => (e: { target: { value: string } }) => setForm((f) => ({ ...f, [key]: e.target.value }));
  return (
    <Card title="Suppliers">
      {refs.isPending ? (
        <Loading />
      ) : refs.error ? (
        <ErrorNotice error={refs.error} />
      ) : refs.data.results.length === 0 ? (
        <EmptyState>No supplier references yet.</EmptyState>
      ) : (
        <Table head={["Supplier", "Our SKU", "Their code", "Buy unit", "Last cost", "Lead time", ""]}>
          {refs.data.results.map((r) => (
            <tr key={r.id}>
              <Td>
                {r.supplier_name} {r.is_preferred ? <Badge tone="info">Preferred</Badge> : null}
              </Td>
              <Td className="font-mono text-xs">{r.sku}</Td>
              <Td className="font-mono text-xs">{r.supplier_sku || "—"}</Td>
              <Td>
                {r.purchase_unit_code ? `${r.purchase_unit_code} (${formatQuantity(r.purchase_unit_factor)} ${product.base_unit_code})` : product.base_unit_code}
              </Td>
              <Td>{r.last_cost ? `${formatPrice(r.last_cost)} ${r.currency}` : "—"}</Td>
              <Td>{r.lead_time_days != null ? `${r.lead_time_days} days` : "—"}</Td>
              <Td className="text-right">
                {canManage ? (
                  <Button variant="ghost" onClick={() => remove.mutate(r.id)}>
                    Remove
                  </Button>
                ) : null}
              </Td>
            </tr>
          ))}
        </Table>
      )}
      {canManage ? (
        <form
          className="mt-4 grid gap-3 sm:grid-cols-3 lg:grid-cols-7 lg:items-end"
          onSubmit={(e) => {
            e.preventDefault();
            if (form.supplier && form.variant) add.mutate();
          }}
        >
          <Field label="Supplier" htmlFor="s-supplier">
            <Select id="s-supplier" value={form.supplier} onChange={set("supplier")}>
              <option value="">Choose…</option>
              {suppliers.data?.results.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Variant" htmlFor="s-variant">
            <Select id="s-variant" value={form.variant} onChange={set("variant")}>
              {product.variants.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.sku}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Their code" htmlFor="s-code">
            <Input id="s-code" value={form.supplier_sku} onChange={set("supplier_sku")} />
          </Field>
          <Field label="Buy unit" htmlFor="s-unit">
            <Select id="s-unit" value={form.purchase_unit} onChange={set("purchase_unit")}>
              <option value="">{product.base_unit_code}</option>
              {product.conversions.filter((c) => c.is_active && c.can_purchase).map((c) => (
                <option key={c.unit} value={c.unit}>
                  {c.unit_code}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Last cost" htmlFor="s-cost">
            <Input id="s-cost" inputMode="decimal" value={form.last_cost} onChange={set("last_cost")} />
          </Field>
          <Field label="Lead days" htmlFor="s-lead">
            <Input id="s-lead" inputMode="numeric" value={form.lead_time_days} onChange={set("lead_time_days")} />
          </Field>
          <Button type="submit" variant="secondary" disabled={add.isPending}>
            Add
          </Button>
          <div className="sm:col-span-3 lg:col-span-7">
            <ErrorNotice error={add.error ?? remove.error} />
          </div>
        </form>
      ) : null}
    </Card>
  );
}
