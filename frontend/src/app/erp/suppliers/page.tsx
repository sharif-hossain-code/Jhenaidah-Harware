"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import { Pager, usePageInRange } from "@/components/erp/pager";
import { Badge, Button, Card, EmptyState, ErrorNotice, Field, Input, Loading, PageHeader, Table, Td } from "@/components/ui";
import { api, type Paginated } from "@/lib/api";
import { canOrganizationWide } from "@/lib/permissions";
import { useMe } from "@/lib/session";
import type { Supplier } from "@/lib/types";
import { useUrlPage } from "@/lib/url-state";

export default function SuppliersPage() {
  const { data: me } = useMe();
  const client = useQueryClient();
  const canManage = canOrganizationWide(me, "suppliers.manage");
  const [page, setPage] = useUrlPage();
  const [form, setForm] = useState({ code: "", name: "", name_ar: "", currency: "QAR" });
  const suppliers = useQuery({ placeholderData: keepPreviousData,
    queryKey: ["suppliers", page],
    queryFn: () => api<Paginated<Supplier>>("/suppliers/", { params: { page: String(page) } }),
  });
  usePageInRange(suppliers, page, setPage);
  const create = useMutation({
    mutationFn: () => api("/suppliers/", { method: "POST", body: form }),
    onSuccess: () => {
      setForm({ code: "", name: "", name_ar: "", currency: "QAR" });
      client.invalidateQueries({ queryKey: ["suppliers"] });
    },
  });
  const toggle = useMutation({
    mutationFn: (s: Supplier) => api(`/suppliers/${s.id}/${s.is_active ? "archive" : "unarchive"}/`, { method: "POST" }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["suppliers"] }),
  });
  return (
    <>
      <PageHeader
        title="Suppliers"
        description="Open a supplier for contacts and terms. Link suppliers to items on each product page."
      />
      {canManage ? (
        <div className="mb-6">
          <Card title="New supplier">
            <form
              className="grid gap-3 sm:grid-cols-[1fr_2fr_2fr_1fr_auto] sm:items-end"
              onSubmit={(e) => {
                e.preventDefault();
                if (form.code.trim() && form.name.trim()) create.mutate();
              }}
            >
              <Field label="Code" htmlFor="sup-code">
                <Input id="sup-code" value={form.code} onChange={(e) => setForm((f) => ({ ...f, code: e.target.value }))} />
              </Field>
              <Field label="Name" htmlFor="sup-name">
                <Input id="sup-name" value={form.name} onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))} />
              </Field>
              <Field label="Arabic name" htmlFor="sup-name-ar">
                <Input id="sup-name-ar" dir="rtl" lang="ar" value={form.name_ar} onChange={(e) => setForm((f) => ({ ...f, name_ar: e.target.value }))} />
              </Field>
              <Field label="Currency" htmlFor="sup-currency">
                <Input id="sup-currency" maxLength={3} value={form.currency} onChange={(e) => setForm((f) => ({ ...f, currency: e.target.value }))} />
              </Field>
              <Button type="submit" disabled={create.isPending}>
                Add
              </Button>
              <div className="sm:col-span-5">
                <ErrorNotice error={create.error} />
              </div>
            </form>
          </Card>
        </div>
      ) : null}
      <Card>
        <ErrorNotice error={toggle.error} />
        {suppliers.isPending ? (
          <Loading />
        ) : suppliers.error ? (
          <ErrorNotice error={suppliers.error} />
        ) : suppliers.data.results.length === 0 ? (
          <EmptyState>No suppliers yet.</EmptyState>
        ) : (
          <>
            <Table stale={suppliers.isPlaceholderData} head={["Code", "Name", "Arabic name", "Currency", "Status", ""]}>
              {suppliers.data.results.map((s) => (
                <tr key={s.id}>
                  <Td className="font-mono">{s.code}</Td>
                  <Td>
                    <Link className="text-blue hover:underline" href={`/erp/suppliers/${s.id}`}>
                      {s.name}
                    </Link>
                  </Td>
                  <Td>
                    <span dir="rtl" lang="ar">
                      {s.name_ar}
                    </span>
                  </Td>
                  <Td>{s.currency}</Td>
                  <Td>{s.is_active ? <Badge tone="success">Active</Badge> : <Badge>Archived</Badge>}</Td>
                  <Td className="text-right">
                    {canManage ? (
                      <Button variant="ghost" onClick={() => toggle.mutate(s)}>
                        {s.is_active ? "Archive" : "Restore"}
                      </Button>
                    ) : null}
                  </Td>
                </tr>
              ))}
            </Table>
            <Pager page={page} count={suppliers.data.count} onChange={setPage} />
          </>
        )}
      </Card>
    </>
  );
}
