"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import { AccountingNav, Amount } from "@/components/accounting/nav";
import { Pager } from "@/components/erp/pager";
import { Badge, Button, Card, EmptyState, ErrorNotice, Field, Input, Loading, PageHeader, Select, Table, Td } from "@/components/ui";
import { SOURCE_LABELS, sourceLabel, type Journal } from "@/lib/accounting";
import { api, type Paginated } from "@/lib/api";
import { canOrganizationWide } from "@/lib/permissions";
import { useMe } from "@/lib/session";

export default function JournalsPage() {
  const { data: me } = useMe();
  const [page, setPage] = useState(1);
  const [filters, setFilters] = useState({ q: "", status: "", source_type: "", date_from: "", date_to: "" });
  const journals = useQuery({
    queryKey: ["/accounting/journals/", filters, page],
    queryFn: () => api<Paginated<Journal>>("/accounting/journals/", { params: { ...filters, page: String(page) } }),
  });
  const set = (name: string, value: string) => {
    setFilters({ ...filters, [name]: value });
    setPage(1);
  };
  return (
    <>
      <PageHeader
        title="Journals"
        description="Posted journals never change. Mistakes in manual journals are corrected with a reversal."
        actions={
          canOrganizationWide(me, "accounting.post_journal") ? (
            <Link href="/erp/accounting/journals/new">
              <Button>New journal</Button>
            </Link>
          ) : null
        }
      />
      <AccountingNav />
      <Card>
        <div className="mb-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          <Field label="Search" htmlFor="j-q">
            <Input id="j-q" value={filters.q} placeholder="Number, memo, document" onChange={(e) => set("q", e.target.value)} />
          </Field>
          <Field label="Status" htmlFor="j-status">
            <Select id="j-status" value={filters.status} onChange={(e) => set("status", e.target.value)}>
              <option value="">All</option>
              <option value="posted">Posted</option>
              <option value="draft">Draft</option>
            </Select>
          </Field>
          <Field label="Source" htmlFor="j-source">
            <Select id="j-source" value={filters.source_type} onChange={(e) => set("source_type", e.target.value)}>
              <option value="">All</option>
              {Object.entries(SOURCE_LABELS)
                .filter(([k]) => k)
                .map(([k, v]) => (
                  <option key={k} value={k}>
                    {v}
                  </option>
                ))}
            </Select>
          </Field>
          <Field label="From" htmlFor="j-from">
            <Input id="j-from" type="date" value={filters.date_from} onChange={(e) => set("date_from", e.target.value)} />
          </Field>
          <Field label="To" htmlFor="j-to">
            <Input id="j-to" type="date" value={filters.date_to} onChange={(e) => set("date_to", e.target.value)} />
          </Field>
        </div>
        {journals.error ? <ErrorNotice error={journals.error} /> : null}
        {!journals.data ? (
          <Loading />
        ) : journals.data.results.length === 0 ? (
          <EmptyState>No journals match.</EmptyState>
        ) : (
          <>
            <Table head={["Number", "Date", "Source", "Memo", "Total", "Status"]}>
              {journals.data.results.map((j) => (
                <tr key={j.id}>
                  <Td className="font-mono text-xs">
                    <Link className="text-blue hover:underline" href={`/erp/accounting/journals/${j.id}`}>
                      {j.number || "Draft"}
                    </Link>
                  </Td>
                  <Td className="whitespace-nowrap">{j.date}</Td>
                  <Td>
                    {j.kind === "manual" ? "Manual" : sourceLabel(j.source_type)}
                    {j.source_number ? <span className="block font-mono text-xs text-muted">{j.source_number}</span> : null}
                  </Td>
                  <Td>
                    <bdi>{j.memo}</bdi>
                  </Td>
                  <Td className="text-right">
                    <Amount value={j.total} />
                  </Td>
                  <Td>
                    <Badge tone={j.status === "posted" ? "success" : "neutral"}>{j.status}</Badge>{" "}
                    {j.reversed_by ? <Badge tone="danger">reversed</Badge> : null}
                  </Td>
                </tr>
              ))}
            </Table>
            <Pager page={page} count={journals.data.count} onChange={setPage} />
          </>
        )}
      </Card>
    </>
  );
}
