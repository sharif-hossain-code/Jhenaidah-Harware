"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { Badge, Button, Card, EmptyState, ErrorNotice, Field, Input, Loading, PageHeader, Select, Table, Td } from "@/components/ui";
import { api, type Paginated } from "@/lib/api";
import { appliesTo, kindLabel, PRICE_LIST_KINDS, useBranches, useCustomerGroups, validity } from "@/lib/catalog";
import { canAnywhere, canOrganizationWide } from "@/lib/permissions";
import { useMe } from "@/lib/session";
import type { Customer, PriceList } from "@/lib/types";

export default function PriceListsPage() {
  const { data: me } = useMe();
  const [creating, setCreating] = useState(false);
  const [kind, setKind] = useState("");
  const lists = useQuery({
    queryKey: ["price-lists", kind],
    queryFn: () => api<Paginated<PriceList>>("/price-lists/", { params: { kind } }),
  });
  const canManage = canOrganizationWide(me, "pricing.manage");
  return (
    <>
      <PageHeader
        title="Price lists"
        description="The most specific list wins: customer, then customer group, then retail or wholesale. Branch lists beat organization-wide lists. Promotions apply only when cheaper."
        actions={canManage ? <Button onClick={() => setCreating(true)}>New price list</Button> : null}
      />
      {creating ? <NewPriceList onCancel={() => setCreating(false)} canSeeCustomers={canAnywhere(me, "customers.view")} /> : null}
      <Card>
        <div className="mb-4 max-w-xs">
          <Select aria-label="Kind" value={kind} onChange={(e) => setKind(e.target.value)}>
            <option value="">All kinds</option>
            {PRICE_LIST_KINDS.map((k) => (
              <option key={k.value} value={k.value}>
                {k.label}
              </option>
            ))}
          </Select>
        </div>
        {lists.isPending ? (
          <Loading />
        ) : lists.error ? (
          <ErrorNotice error={lists.error} />
        ) : lists.data.results.length === 0 ? (
          <EmptyState>No price lists yet. Products use their own retail and wholesale prices.</EmptyState>
        ) : (
          <Table head={["Code", "Name", "Kind", "Applies to", "Valid", "Priority", "Prices", "Status"]}>
            {lists.data.results.map((l) => (
              <tr key={l.id}>
                <Td className="font-mono">
                  <Link href={`/erp/price-lists/${l.id}`} className="text-blue hover:underline">
                    {l.code}
                  </Link>
                </Td>
                <Td>{l.name}</Td>
                <Td>
                  <Badge tone={l.kind === "promotion" ? "info" : "neutral"}>{kindLabel(l.kind)}</Badge>
                </Td>
                <Td>{appliesTo(l)}</Td>
                <Td>{validity(l)}</Td>
                <Td>{l.priority}</Td>
                <Td>{l.line_count}</Td>
                <Td>{l.is_active ? <Badge tone="success">Active</Badge> : <Badge>Archived</Badge>}</Td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
    </>
  );
}

function NewPriceList({ onCancel, canSeeCustomers }: { onCancel: () => void; canSeeCustomers: boolean }) {
  const router = useRouter();
  const client = useQueryClient();
  const branches = useBranches();
  const groups = useCustomerGroups(canSeeCustomers);
  const [customerSearch, setCustomerSearch] = useState("");
  const customers = useQuery({
    queryKey: ["customers", "search", customerSearch],
    queryFn: () => api<Paginated<Customer>>("/customers/", { params: { search: customerSearch, is_active: "true" } }),
    enabled: canSeeCustomers,
  });
  const [form, setForm] = useState({
    code: "",
    name: "",
    kind: "retail",
    branch: "",
    customer_group: "",
    customer: "",
    priority: "0",
    valid_from: "",
    valid_to: "",
  });
  const create = useMutation({
    mutationFn: () =>
      api<PriceList>("/price-lists/", {
        method: "POST",
        body: {
          ...form,
          branch: form.branch || null,
          customer_group: form.customer_group || null,
          customer: form.customer || null,
          priority: Number(form.priority) || 0,
          valid_from: form.valid_from || null,
          valid_to: form.valid_to || null,
        },
      }),
    onSuccess: (list) => {
      client.invalidateQueries({ queryKey: ["price-lists"] });
      router.push(`/erp/price-lists/${list.id}`);
    },
  });
  const set = (key: keyof typeof form) => (e: { target: { value: string } }) => setForm((f) => ({ ...f, [key]: e.target.value }));

  function submit(event: FormEvent) {
    event.preventDefault();
    if (form.code.trim() && form.name.trim()) create.mutate();
  }

  return (
    <div className="mb-6">
      <Card title="New price list">
        <form onSubmit={submit} className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3" noValidate>
          <div className="sm:col-span-2 lg:col-span-3">
            <ErrorNotice error={create.error} />
          </div>
          <Field label="Code" htmlFor="pl-code">
            <Input id="pl-code" value={form.code} onChange={set("code")} />
          </Field>
          <Field label="Name" htmlFor="pl-name">
            <Input id="pl-name" value={form.name} onChange={set("name")} />
          </Field>
          <Field label="Kind" htmlFor="pl-kind">
            <Select id="pl-kind" value={form.kind} onChange={(e) => setForm((f) => ({ ...f, kind: e.target.value, customer: "", customer_group: "" }))}>
              {PRICE_LIST_KINDS.map((k) => (
                <option key={k.value} value={k.value}>
                  {k.label}
                </option>
              ))}
            </Select>
          </Field>
          {form.kind === "customer_group" || form.kind === "promotion" ? (
            <Field label={form.kind === "promotion" ? "Only for group (optional)" : "Customer group"} htmlFor="pl-group">
              <Select id="pl-group" value={form.customer_group} onChange={set("customer_group")}>
                <option value="">{form.kind === "promotion" ? "Everyone" : "Choose…"}</option>
                {groups.data?.map((g) => (
                  <option key={g.id} value={g.id}>
                    {g.name}
                  </option>
                ))}
              </Select>
            </Field>
          ) : null}
          {form.kind === "customer" ? (
            <Field label="Customer" htmlFor="pl-customer">
              <div className="space-y-1">
                <Input aria-label="Search customers" placeholder="Search name or code" value={customerSearch} onChange={(e) => setCustomerSearch(e.target.value)} />
                <Select id="pl-customer" value={form.customer} onChange={set("customer")}>
                  <option value="">Choose…</option>
                  {customers.data?.results.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.code} · {c.name}
                    </option>
                  ))}
                </Select>
              </div>
            </Field>
          ) : null}
          <Field label="Branch" htmlFor="pl-branch" hint="Leave empty for every branch">
            <Select id="pl-branch" value={form.branch} onChange={set("branch")}>
              <option value="">All branches</option>
              {branches.data?.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.code} · {b.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Priority" htmlFor="pl-priority" hint="Higher wins among lists of the same kind">
            <Input id="pl-priority" inputMode="numeric" value={form.priority} onChange={set("priority")} />
          </Field>
          <Field label="Valid from" htmlFor="pl-from">
            <Input id="pl-from" type="date" value={form.valid_from} onChange={set("valid_from")} />
          </Field>
          <Field label="Valid to" htmlFor="pl-to">
            <Input id="pl-to" type="date" value={form.valid_to} onChange={set("valid_to")} />
          </Field>
          <div className="flex justify-end gap-2 sm:col-span-2 lg:col-span-3">
            <Button type="button" variant="secondary" onClick={onCancel}>
              Cancel
            </Button>
            <Button type="submit" disabled={create.isPending}>
              Create
            </Button>
          </div>
        </form>
      </Card>
    </div>
  );
}
