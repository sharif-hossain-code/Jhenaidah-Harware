"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { BackLink } from "@/components/inventory/parts";
import {
  Button,
  Card,
  EmptyState,
  ErrorNotice,
  Field,
  Input,
  Loading,
  PageHeader,
  Select,
  Table,
  Td,
} from "@/components/ui";
import { api, type Paginated } from "@/lib/api";
import { useCategories } from "@/lib/catalog";
import { canOrganizationWide, formatDateTime } from "@/lib/permissions";
import { useMe } from "@/lib/session";
import type { Product } from "@/lib/types";
import type { WarrantyAssignment, WarrantyPolicy } from "@/lib/warranty";

export default function WarrantyPoliciesPage() {
  const { data: me } = useMe();
  const manage = canOrganizationWide(me, "warranty.policy");
  const policies = useQuery({
    queryKey: ["warranty-policies"],
    queryFn: () => api<Paginated<WarrantyPolicy>>("/warranty-policies/"),
  });
  const assignments = useQuery({
    queryKey: ["warranty-policies", "assignments"],
    queryFn: () => api<WarrantyAssignment[]>("/warranty-policies/assignments/"),
  });
  return (
    <>
      <BackLink href="/erp/warranty">Warranty claims</BackLink>
      <PageHeader
        title="Warranty policies"
        description="A policy's terms never change once created. To change the cover of a product or category, give it another policy from today: goods already sold keep the policy they were sold with."
      />
      {manage ? <NewPolicy /> : null}
      <div className="mt-6">
        <Card title="Policies">
          {policies.isPending ? (
            <Loading />
          ) : policies.error ? (
            <ErrorNotice error={policies.error} />
          ) : policies.data.results.length === 0 ? (
            <EmptyState>No policies yet.</EmptyState>
          ) : (
            <Table head={["Code", "Name", "Months", "Terms", "Active"]}>
              {policies.data.results.map((p) => (
                <tr key={p.id}>
                  <Td className="font-mono text-xs">{p.code}</Td>
                  <Td>{p.name}</Td>
                  <Td>{p.duration_months}</Td>
                  <Td className="max-w-md text-xs">{p.terms}</Td>
                  <Td>{p.is_active ? "Yes" : "Archived"}</Td>
                </tr>
              ))}
            </Table>
          )}
        </Card>
      </div>
      {manage && policies.data ? (
        <div className="mt-6">
          <Assign policies={policies.data.results.filter((p) => p.is_active)} />
        </div>
      ) : null}
      <div className="mt-6">
        <Card title="Which products are covered">
          {assignments.isPending ? (
            <Loading />
          ) : assignments.error ? (
            <ErrorNotice error={assignments.error} />
          ) : assignments.data.length === 0 ? (
            <EmptyState>Nothing is covered yet.</EmptyState>
          ) : (
            <Table head={["Covers", "Policy", "From", "Until"]}>
              {assignments.data.map((a) => (
                <tr key={a.id}>
                  <Td>
                    {a.product_name
                      ? `Product: ${a.product_name}`
                      : `Category: ${a.category_name}`}
                  </Td>
                  <Td className="font-mono text-xs">
                    {a.policy_code ?? "No warranty"}
                  </Td>
                  <Td className="text-xs">{formatDateTime(a.valid_from)}</Td>
                  <Td className="text-xs">
                    {a.valid_to ? formatDateTime(a.valid_to) : "Now"}
                  </Td>
                </tr>
              ))}
            </Table>
          )}
        </Card>
      </div>
    </>
  );
}

function NewPolicy() {
  const client = useQueryClient();
  const [form, setForm] = useState({
    code: "",
    name: "",
    duration_months: "12",
    terms: "",
  });
  const create = useMutation({
    mutationFn: () =>
      api<WarrantyPolicy>("/warranty-policies/", {
        method: "POST",
        body: { ...form, duration_months: Number(form.duration_months) },
      }),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["warranty-policies"] });
      setForm({ code: "", name: "", duration_months: "12", terms: "" });
    },
  });
  const valid =
    form.code.trim() &&
    form.name.trim() &&
    /^\d{1,3}$/.test(form.duration_months) &&
    form.terms.trim();
  const set = (k: keyof typeof form) => (e: { target: { value: string } }) =>
    setForm((f) => ({ ...f, [k]: e.target.value }));
  return (
    <Card title="New policy">
      <div className="grid gap-3 sm:grid-cols-3">
        <Field label="Code" htmlFor="policy-code">
          <Input id="policy-code" value={form.code} onChange={set("code")} />
        </Field>
        <Field label="Name" htmlFor="policy-name">
          <Input id="policy-name" value={form.name} onChange={set("name")} />
        </Field>
        <Field label="Months" htmlFor="policy-months">
          <Input
            id="policy-months"
            inputMode="numeric"
            value={form.duration_months}
            onChange={set("duration_months")}
          />
        </Field>
        <div className="sm:col-span-3">
          <Field
            label="Terms"
            htmlFor="policy-terms"
            hint="What is covered and what is not"
          >
            <Input
              id="policy-terms"
              value={form.terms}
              onChange={set("terms")}
            />
          </Field>
        </div>
      </div>
      <div className="mt-3 flex gap-2">
        <Button
          disabled={!valid || create.isPending}
          onClick={() => create.mutate()}
        >
          Create policy
        </Button>
      </div>
      <ErrorNotice error={create.error} />
    </Card>
  );
}

function Assign({ policies }: { policies: WarrantyPolicy[] }) {
  const client = useQueryClient();
  const categories = useCategories();
  const [policy, setPolicy] = useState("");
  const [kind, setKind] = useState<"category" | "product">("category");
  const [category, setCategory] = useState("");
  const [term, setTerm] = useState("");
  const [product, setProduct] = useState("");
  const products = useQuery({
    queryKey: ["products", "warranty", term],
    queryFn: () =>
      api<Paginated<Product>>("/products/", {
        params: { search: term.trim() },
      }),
    enabled: kind === "product" && term.trim().length >= 2,
  });
  const assign = useMutation({
    mutationFn: () =>
      api<WarrantyAssignment>("/warranty-policies/assign/", {
        method: "POST",
        body: {
          policy: policy === "none" ? null : policy,
          ...(kind === "category" ? { category } : { product }),
        },
      }),
    onSuccess: () =>
      client.invalidateQueries({ queryKey: ["warranty-policies"] }),
  });
  const target = kind === "category" ? category : product;
  return (
    <Card title="Cover a product or category">
      <div className="flex flex-wrap items-end gap-3">
        <Field label="Policy" htmlFor="assign-policy">
          <Select
            id="assign-policy"
            value={policy}
            onChange={(e) => setPolicy(e.target.value)}
          >
            <option value="">Choose</option>
            {policies.map((p) => (
              <option key={p.id} value={p.id}>
                {p.code} · {p.name}
              </option>
            ))}
            <option value="none">No warranty</option>
          </Select>
        </Field>
        <Field label="Covers" htmlFor="assign-kind">
          <Select
            id="assign-kind"
            value={kind}
            onChange={(e) => setKind(e.target.value as "category" | "product")}
          >
            <option value="category">A category</option>
            <option value="product">One product</option>
          </Select>
        </Field>
        {kind === "category" ? (
          <Field label="Category" htmlFor="assign-category">
            <Select
              id="assign-category"
              value={category}
              onChange={(e) => setCategory(e.target.value)}
            >
              <option value="">Choose</option>
              {(categories.data ?? []).map((c) => (
                <option key={c.id} value={c.id}>
                  {c.path || c.name}
                </option>
              ))}
            </Select>
          </Field>
        ) : (
          <>
            <Field label="Find product" htmlFor="assign-search">
              <Input
                id="assign-search"
                value={term}
                onChange={(e) => setTerm(e.target.value)}
              />
            </Field>
            <Field label="Product" htmlFor="assign-product">
              <Select
                id="assign-product"
                value={product}
                onChange={(e) => setProduct(e.target.value)}
              >
                <option value="">Choose</option>
                {(products.data?.results ?? []).map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </Select>
            </Field>
          </>
        )}
        <Button
          disabled={!policy || !target || assign.isPending}
          onClick={() => assign.mutate()}
        >
          Apply from today
        </Button>
      </div>
      <ErrorNotice error={assign.error} />
    </Card>
  );
}
