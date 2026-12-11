"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { Pager, usePageInRange } from "@/components/erp/pager";
import { Badge, Button, Card, EmptyState, ErrorNotice, Field, Input, Loading, PageHeader, Select, Table, Td } from "@/components/ui";
import { api, ApiError, type Paginated } from "@/lib/api";
import { PRODUCT_TYPES, useBrands, useCategories, useUnits } from "@/lib/catalog";
import { formatPrice, isDecimal } from "@/lib/decimal";
import { canOrganizationWide } from "@/lib/permissions";
import { useMe } from "@/lib/session";
import type { Product, ProductDetail } from "@/lib/types";
import { useUrlPage, useUrlState } from "@/lib/url-state";

export default function ProductsPage() {
  const { data: me } = useMe();
  const [query, setQuery] = useUrlState("q");
  const [category, setCategory] = useUrlState("category");
  const [brand, setBrand] = useUrlState("brand");
  const [isActive, setIsActive] = useUrlState("status", "true");
  const [search, setSearch] = useState(query);
  const filters = { search: query, category, brand, is_active: isActive === "all" ? "" : isActive };
  const [page, setPage] = useUrlPage();
  const [creating, setCreating] = useState(false);
  const categories = useCategories();
  const brands = useBrands();
  const products = useQuery({ placeholderData: keepPreviousData,
    queryKey: ["products", filters, page],
    queryFn: () => api<Paginated<Product>>("/products/", { params: { ...filters, page: String(page) } }),
  });
  usePageInRange(products, page, setPage);
  const canCreate = canOrganizationWide(me, "products.create");
  const canImport = canCreate && canOrganizationWide(me, "products.update");
  const exportQuery = new URLSearchParams(
    Object.entries(filters).filter(([, v]) => v) as [string, string][],
  ).toString();

  function applySearch(event: FormEvent) {
    event.preventDefault();
    setPage(1);
    setQuery(search);
  }

  return (
    <>
      <PageHeader
        title="Products"
        description="Every sellable item has its own SKU. Prices shown are the product's reference prices per base unit."
        actions={
          <div className="flex flex-wrap gap-2">
            <a className="rounded-md border border-border bg-surface px-3.5 py-2 text-sm font-medium hover:bg-background" href={`/api/v1/products/export/?file_type=xlsx&${exportQuery}`}>
              Export Excel
            </a>
            <a className="rounded-md border border-border bg-surface px-3.5 py-2 text-sm font-medium hover:bg-background" href={`/api/v1/products/export/?file_type=csv&${exportQuery}`}>
              Export CSV
            </a>
            {canImport ? (
              <Link className="rounded-md border border-border bg-surface px-3.5 py-2 text-sm font-medium hover:bg-background" href="/erp/products/import">
                Import
              </Link>
            ) : null}
            {canCreate ? <Button onClick={() => setCreating(true)}>New product</Button> : null}
          </div>
        }
      />
      {creating ? <NewProduct onCancel={() => setCreating(false)} /> : null}
      <Card>
        <form onSubmit={applySearch} className="mb-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-[2fr_1fr_1fr_1fr_auto]" role="search">
          <Input
            aria-label="Search products"
            placeholder="Name, SKU, brand or barcode"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          <Select
            aria-label="Category"
            value={filters.category}
            onChange={(e) => {
              setPage(1);
              setCategory(e.target.value);
            }}
          >
            <option value="">All categories</option>
            {categories.data?.map((c) => (
              <option key={c.id} value={c.id}>
                {c.path}
              </option>
            ))}
          </Select>
          <Select
            aria-label="Brand"
            value={filters.brand}
            onChange={(e) => {
              setPage(1);
              setBrand(e.target.value);
            }}
          >
            <option value="">All brands</option>
            {brands.data?.map((b) => (
              <option key={b.id} value={b.id}>
                {b.name}
              </option>
            ))}
          </Select>
          <Select
            aria-label="Status"
            value={isActive}
            onChange={(e) => {
              setPage(1);
              setIsActive(e.target.value);
            }}
          >
            <option value="true">Active</option>
            <option value="false">Archived</option>
            <option value="all">All</option>
          </Select>
          <Button type="submit" variant="secondary">
            Search
          </Button>
        </form>
        {products.isPending ? (
          <Loading />
        ) : products.error ? (
          <ErrorNotice error={products.error} />
        ) : products.data.results.length === 0 ? (
          <EmptyState>No products match.</EmptyState>
        ) : (
          <>
            <Table stale={products.isPlaceholderData} head={["Product", "SKU", "Category", "Brand", "Unit", "Retail", "Status"]}>
              {products.data.results.map((p) => (
                <tr key={p.id}>
                  <Td>
                    <Link href={`/erp/products/${p.id}`} className="font-medium text-blue hover:underline">
                      {p.name}
                    </Link>
                    {p.name_ar ? (
                      <span dir="rtl" lang="ar" className="block text-xs text-muted">
                        {p.name_ar}
                      </span>
                    ) : null}
                  </Td>
                  <Td className="font-mono text-xs">
                    {p.variants.map((v) => v.sku).join(", ")}
                  </Td>
                  <Td>{p.category_name ?? "—"}</Td>
                  <Td>{p.brand_name ?? "—"}</Td>
                  <Td>{p.base_unit_code}</Td>
                  <Td>
                    {p.variants.length === 1 ? formatPrice(p.variants[0].retail_price) : `${p.variants.length} variants`}
                  </Td>
                  <Td>{p.is_active ? <Badge tone="success">Active</Badge> : <Badge>Archived</Badge>}</Td>
                </tr>
              ))}
            </Table>
            <Pager page={page} count={products.data.count} onChange={setPage} />
          </>
        )}
      </Card>
    </>
  );
}

function NewProduct({ onCancel }: { onCancel: () => void }) {
  const router = useRouter();
  const client = useQueryClient();
  const units = useUnits();
  const categories = useCategories();
  const brands = useBrands();
  const [form, setForm] = useState({
    name: "",
    name_ar: "",
    category: "",
    brand: "",
    product_type: "stocked",
    base_unit: "",
    sku: "",
    barcode: "",
    retail_price: "",
    wholesale_price: "",
    minimum_price: "",
  });
  const [invalid, setInvalid] = useState<Record<string, string>>({});
  const create = useMutation({
    mutationFn: () =>
      api<ProductDetail>("/products/", {
        method: "POST",
        body: {
          name: form.name,
          name_ar: form.name_ar,
          category: form.category || null,
          brand: form.brand || null,
          product_type: form.product_type,
          base_unit: form.base_unit,
          variants: [
            {
              sku: form.sku,
              barcode: form.barcode,
              retail_price: form.retail_price || null,
              wholesale_price: form.wholesale_price || null,
              minimum_price: form.minimum_price || null,
            },
          ],
        },
      }),
    onSuccess: (product) => {
      client.invalidateQueries({ queryKey: ["products"] });
      router.push(`/erp/products/${product.id}`);
    },
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    const errors: Record<string, string> = {};
    if (!form.name.trim()) errors.name = "Required";
    if (!form.base_unit) errors.base_unit = "Choose the unit stock is counted in";
    if (!form.sku.trim()) errors.sku = "Required";
    for (const key of ["retail_price", "wholesale_price", "minimum_price"] as const) {
      if (form[key] && !isDecimal(form[key])) errors[key] = "Enter an amount like 12.50";
    }
    setInvalid(errors);
    if (Object.keys(errors).length === 0) create.mutate();
  }

  const set = (key: keyof typeof form) => (e: { target: { value: string } }) => setForm((f) => ({ ...f, [key]: e.target.value }));
  const fieldErrors = create.error instanceof ApiError ? create.error.fieldErrors() : {};
  return (
    <div className="mb-6">
      <Card title="New product">
        <form onSubmit={submit} className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3" noValidate>
          <div className="sm:col-span-2 lg:col-span-3">
            <ErrorNotice error={create.error} />
          </div>
          <Field label="Name" htmlFor="p-name" error={invalid.name ?? fieldErrors.name}>
            <Input id="p-name" value={form.name} onChange={set("name")} aria-invalid={!!invalid.name} />
          </Field>
          <Field label="Arabic name" htmlFor="p-name-ar">
            <Input id="p-name-ar" dir="rtl" lang="ar" value={form.name_ar} onChange={set("name_ar")} />
          </Field>
          <Field label="Base unit" htmlFor="p-unit" error={invalid.base_unit} hint="Stock is counted in this unit. Add pack units after saving.">
            <Select id="p-unit" value={form.base_unit} onChange={set("base_unit")} aria-invalid={!!invalid.base_unit}>
              <option value="">Choose…</option>
              {units.data?.filter((u) => u.is_active).map((u) => (
                <option key={u.id} value={u.id}>
                  {u.code} · {u.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Category" htmlFor="p-category">
            <Select id="p-category" value={form.category} onChange={set("category")}>
              <option value="">None</option>
              {categories.data?.filter((c) => c.is_active).map((c) => (
                <option key={c.id} value={c.id}>
                  {c.path}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Brand" htmlFor="p-brand">
            <Select id="p-brand" value={form.brand} onChange={set("brand")}>
              <option value="">None</option>
              {brands.data?.filter((b) => b.is_active).map((b) => (
                <option key={b.id} value={b.id}>
                  {b.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Type" htmlFor="p-type">
            <Select id="p-type" value={form.product_type} onChange={set("product_type")}>
              {PRODUCT_TYPES.map((t) => (
                <option key={t.value} value={t.value}>
                  {t.label}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="SKU" htmlFor="p-sku" error={invalid.sku} hint="Unique code, no spaces">
            <Input id="p-sku" className="font-mono" value={form.sku} onChange={set("sku")} aria-invalid={!!invalid.sku} />
          </Field>
          <Field label="Barcode (optional)" htmlFor="p-barcode">
            <Input id="p-barcode" className="font-mono" value={form.barcode} onChange={set("barcode")} />
          </Field>
          <div />
          <Field label="Retail price per base unit (QAR)" htmlFor="p-retail" error={invalid.retail_price}>
            <Input id="p-retail" inputMode="decimal" value={form.retail_price} onChange={set("retail_price")} />
          </Field>
          <Field label="Wholesale price (QAR)" htmlFor="p-wholesale" error={invalid.wholesale_price}>
            <Input id="p-wholesale" inputMode="decimal" value={form.wholesale_price} onChange={set("wholesale_price")} />
          </Field>
          <Field label="Minimum selling price (QAR)" htmlFor="p-minimum" error={invalid.minimum_price}>
            <Input id="p-minimum" inputMode="decimal" value={form.minimum_price} onChange={set("minimum_price")} />
          </Field>
          <div className="flex justify-end gap-2 sm:col-span-2 lg:col-span-3">
            <Button type="button" variant="secondary" onClick={onCancel}>
              Cancel
            </Button>
            <Button type="submit" disabled={create.isPending}>
              {create.isPending ? "Saving…" : "Create product"}
            </Button>
          </div>
        </form>
      </Card>
    </div>
  );
}
