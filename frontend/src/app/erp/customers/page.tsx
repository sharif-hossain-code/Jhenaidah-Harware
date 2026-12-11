"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState, type FormEvent } from "react";

import { Pager, usePageInRange } from "@/components/erp/pager";
import { Badge, Button, Card, EmptyState, ErrorNotice, Field, Input, Loading, PageHeader, Select, Table, Td } from "@/components/ui";
import { api, type Paginated } from "@/lib/api";
import { useCustomerGroups } from "@/lib/catalog";
import { canOrganizationWide } from "@/lib/permissions";
import { useMe } from "@/lib/session";
import type { Customer, CustomerGroup } from "@/lib/types";
import { useUrlPage, useUrlState } from "@/lib/url-state";

const CUSTOMER_TYPES = [
  ["retail", "Retail"],
  ["wholesale", "Wholesale"],
  ["contractor", "Contractor"],
  ["construction", "Construction company"],
  ["corporate", "Corporate"],
] as const;

export default function CustomersPage() {
  const { data: me } = useMe();
  const canManage = canOrganizationWide(me, "customers.manage");
  const [query, setQuery] = useUrlState("q");
  const [search, setSearch] = useState(query);
  const [page, setPage] = useUrlPage();
  const [editing, setEditing] = useState<Customer | "new" | null>(null);
  const customers = useQuery({ placeholderData: keepPreviousData,
    queryKey: ["customers", query, page],
    queryFn: () => api<Paginated<Customer>>("/customers/", { params: { search: query, page: String(page) } }),
  });
  usePageInRange(customers, page, setPage);
  return (
    <>
      <PageHeader
        title="Customers"
        description="Customer groups and price types decide which price list applies. Open a customer for contacts, credit, statement, purchase history and the communication log."
        actions={canManage ? <Button onClick={() => setEditing("new")}>New customer</Button> : null}
      />
      {editing ? <CustomerForm customer={editing === "new" ? null : editing} onDone={() => setEditing(null)} /> : null}
      <div className="grid gap-6 xl:grid-cols-[2fr_1fr]">
        <Card>
          <form
            role="search"
            className="mb-4 flex gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              setPage(1);
              setQuery(search);
            }}
          >
            <Input aria-label="Search customers" placeholder="Code, name or phone" value={search} onChange={(e) => setSearch(e.target.value)} />
            <Button type="submit" variant="secondary">
              Search
            </Button>
          </form>
          {customers.isPending ? (
            <Loading />
          ) : customers.error ? (
            <ErrorNotice error={customers.error} />
          ) : customers.data.results.length === 0 ? (
            <EmptyState>No customers found.</EmptyState>
          ) : (
            <>
              <Table stale={customers.isPlaceholderData} head={["Code", "Name", "Type", "Group", "Prices", "Phone", "Status", ""]}>
                {customers.data.results.map((c) => (
                  <tr key={c.id}>
                    <Td className="font-mono">{c.code}</Td>
                    <Td>
                      <Link className="text-blue hover:underline" href={`/erp/customers/${c.id}`}>
                        {c.name}
                      </Link>
                      {c.name_ar ? (
                        <span dir="rtl" lang="ar" className="block text-xs text-muted">
                          {c.name_ar}
                        </span>
                      ) : null}
                    </Td>
                    <Td>{CUSTOMER_TYPES.find(([v]) => v === c.customer_type)?.[1]}</Td>
                    <Td>{c.group_name ?? "—"}</Td>
                    <Td>
                      <Badge tone="info">{c.effective_price_type}</Badge>
                    </Td>
                    <Td>{c.phone || "—"}</Td>
                    <Td>{c.is_active ? <Badge tone="success">Active</Badge> : <Badge>Archived</Badge>}</Td>
                    <Td className="text-right">
                      {canManage ? (
                        <Button variant="ghost" onClick={() => setEditing(c)}>
                          Edit
                        </Button>
                      ) : null}
                    </Td>
                  </tr>
                ))}
              </Table>
              <Pager page={page} count={customers.data.count} onChange={setPage} />
            </>
          )}
        </Card>
        <Groups canManage={canManage} />
      </div>
    </>
  );
}

function CustomerForm({ customer, onDone }: { customer: Customer | null; onDone: () => void }) {
  const client = useQueryClient();
  const groups = useCustomerGroups();
  const [form, setForm] = useState({
    code: customer?.code ?? "",
    name: customer?.name ?? "",
    name_ar: customer?.name_ar ?? "",
    customer_type: customer?.customer_type ?? "retail",
    group: customer?.group ?? "",
    price_type: customer?.price_type ?? "",
    phone: customer?.phone ?? "",
    email: customer?.email ?? "",
    commercial_registration: customer?.commercial_registration ?? "",
    tax_number: customer?.tax_number ?? "",
    notes: customer?.notes ?? "",
  });
  const save = useMutation({
    mutationFn: () => {
      const body = { ...form, group: form.group || null };
      return customer ? api(`/customers/${customer.id}/`, { method: "PATCH", body }) : api("/customers/", { method: "POST", body });
    },
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["customers"] });
      onDone();
    },
  });
  const archive = useMutation({
    mutationFn: () => api(`/customers/${customer?.id}/${customer?.is_active ? "archive" : "unarchive"}/`, { method: "POST" }),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["customers"] });
      onDone();
    },
  });
  const set = (key: keyof typeof form) => (e: { target: { value: string } }) => setForm((f) => ({ ...f, [key]: e.target.value }));
  function submit(event: FormEvent) {
    event.preventDefault();
    if (form.code.trim() && form.name.trim()) save.mutate();
  }
  return (
    <div className="mb-6">
      <Card title={customer ? `Edit ${customer.code}` : "New customer"}>
        <form onSubmit={submit} className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4" noValidate>
          <div className="sm:col-span-2 lg:col-span-4">
            <ErrorNotice error={save.error ?? archive.error} />
          </div>
          <Field label="Code" htmlFor="cu-code">
            <Input id="cu-code" value={form.code} onChange={set("code")} />
          </Field>
          <Field label="Name" htmlFor="cu-name">
            <Input id="cu-name" value={form.name} onChange={set("name")} />
          </Field>
          <Field label="Arabic name" htmlFor="cu-name-ar">
            <Input id="cu-name-ar" dir="rtl" lang="ar" value={form.name_ar} onChange={set("name_ar")} />
          </Field>
          <Field label="Type" htmlFor="cu-type">
            <Select id="cu-type" value={form.customer_type} onChange={set("customer_type")}>
              {CUSTOMER_TYPES.map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Group" htmlFor="cu-group">
            <Select id="cu-group" value={form.group} onChange={set("group")}>
              <option value="">None</option>
              {groups.data?.map((g) => (
                <option key={g.id} value={g.id}>
                  {g.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Price type" htmlFor="cu-price-type" hint="Empty: from the group, or retail for retail customers">
            <Select id="cu-price-type" value={form.price_type} onChange={set("price_type")}>
              <option value="">Automatic</option>
              <option value="retail">Retail</option>
              <option value="wholesale">Wholesale</option>
            </Select>
          </Field>
          <Field label="Phone" htmlFor="cu-phone">
            <Input id="cu-phone" type="tel" value={form.phone} onChange={set("phone")} />
          </Field>
          <Field label="Email" htmlFor="cu-email">
            <Input id="cu-email" type="email" value={form.email} onChange={set("email")} />
          </Field>
          <Field label="Commercial registration" htmlFor="cu-cr">
            <Input id="cu-cr" value={form.commercial_registration} onChange={set("commercial_registration")} />
          </Field>
          <Field label="Tax number" htmlFor="cu-tax">
            <Input id="cu-tax" value={form.tax_number} onChange={set("tax_number")} />
          </Field>
          <div className="sm:col-span-2">
            <Field label="Notes" htmlFor="cu-notes">
              <Input id="cu-notes" value={form.notes} onChange={set("notes")} />
            </Field>
          </div>
          <div className="flex flex-wrap justify-end gap-2 sm:col-span-2 lg:col-span-4">
            {customer ? (
              <Button type="button" variant="secondary" onClick={() => archive.mutate()}>
                {customer.is_active ? "Archive" : "Restore"}
              </Button>
            ) : null}
            <Button type="button" variant="secondary" onClick={onDone}>
              Cancel
            </Button>
            <Button type="submit" disabled={save.isPending}>
              Save
            </Button>
          </div>
        </form>
      </Card>
    </div>
  );
}

function Groups({ canManage }: { canManage: boolean }) {
  const client = useQueryClient();
  const groups = useCustomerGroups();
  const [form, setForm] = useState({ code: "", name: "", price_type: "wholesale" });
  const create = useMutation({
    mutationFn: () => api<CustomerGroup>("/customer-groups/", { method: "POST", body: form }),
    onSuccess: () => {
      setForm({ code: "", name: "", price_type: "wholesale" });
      client.invalidateQueries({ queryKey: ["customer-groups"] });
    },
  });
  return (
    <Card title="Customer groups">
      {groups.isPending ? (
        <Loading />
      ) : groups.error ? (
        <ErrorNotice error={groups.error} />
      ) : groups.data.length === 0 ? (
        <EmptyState>No groups yet.</EmptyState>
      ) : (
        <ul className="divide-y divide-border text-sm">
          {groups.data.map((g) => (
            <li key={g.id} className="flex items-center justify-between py-2">
              <span>
                <span className="font-mono text-xs text-muted">{g.code}</span> {g.name}
              </span>
              <Badge tone="info">{g.price_type}</Badge>
            </li>
          ))}
        </ul>
      )}
      {canManage ? (
        <form
          className="mt-4 grid gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (form.code.trim() && form.name.trim()) create.mutate();
          }}
        >
          <div className="grid grid-cols-2 gap-2">
            <Input aria-label="Group code" placeholder="Code" value={form.code} onChange={(e) => setForm((f) => ({ ...f, code: e.target.value }))} />
            <Select aria-label="Group price type" value={form.price_type} onChange={(e) => setForm((f) => ({ ...f, price_type: e.target.value }))}>
              <option value="retail">Retail prices</option>
              <option value="wholesale">Wholesale prices</option>
            </Select>
          </div>
          <Input aria-label="Group name" placeholder="Name, e.g. Contractors" value={form.name} onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))} />
          <Button type="submit" variant="secondary" disabled={create.isPending}>
            Add group
          </Button>
          <ErrorNotice error={create.error} />
        </form>
      ) : null}
    </Card>
  );
}
