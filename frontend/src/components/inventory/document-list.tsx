"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { type ReactNode } from "react";

import { Pager, usePageInRange } from "@/components/erp/pager";
import { Card, EmptyState, ErrorNotice, Field, Input, Loading, Select, Table, Td } from "@/components/ui";
import { api, type Paginated } from "@/lib/api";
import { formatDateTime } from "@/lib/permissions";

import { StatusBadge, WarehouseSelect } from "./parts";
import { useUrlPage, useUrlState, useUrlText } from "@/lib/url-state";

type Doc = { id: string; number: string; status?: string; status_label?: string; created_at?: string; received_at?: string };

export type Column<T> = { head: string; cell: (doc: T) => ReactNode };

/** A paged, filterable list of warehouse documents linking to their detail pages. */
export function DocumentList<T extends Doc>({
  path,
  queryKey,
  basePath,
  columns,
  statuses,
  empty,
}: {
  path: string;
  queryKey: string;
  basePath: string | null;
  columns: Column<T>[];
  statuses?: [string, string][];
  empty: string;
}) {
  const [warehouse, setWarehouse] = useUrlState("warehouse");
  const [status, setStatus] = useUrlState("status");
  const [search, setSearch] = useUrlText("q");
  const [page, setPage] = useUrlPage();
  const params: Record<string, string> = { page: String(page) };
  if (warehouse) params.warehouse = warehouse;
  if (status) params.status = status;
  if (search.trim()) params.search = search.trim();
  const docs = useQuery({ placeholderData: keepPreviousData, queryKey: [queryKey, params], queryFn: () => api<Paginated<T>>(path, { params }) });
  usePageInRange(docs, page, setPage);

  return (
    <Card>
      <div className="mb-4 grid gap-3 sm:grid-cols-3 sm:items-end">
        <WarehouseSelect id={`${queryKey}-warehouse`} label="Warehouse" value={warehouse} allowAll onChange={(v) => { setWarehouse(v); setPage(1); }} />
        {statuses ? (
          <Field label="Status" htmlFor={`${queryKey}-status`}>
            <Select id={`${queryKey}-status`} value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}>
              <option value="">All</option>
              {statuses.map(([v, l]) => (
                <option key={v} value={v}>
                  {l}
                </option>
              ))}
            </Select>
          </Field>
        ) : null}
        <Field label="Number" htmlFor={`${queryKey}-search`}>
          <Input id={`${queryKey}-search`} value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} />
        </Field>
      </div>
      {docs.isPending ? (
        <Loading />
      ) : docs.error ? (
        <ErrorNotice error={docs.error} />
      ) : docs.data.results.length === 0 ? (
        <EmptyState>{empty}</EmptyState>
      ) : (
        <>
          <Table stale={docs.isPlaceholderData} head={["Number", ...(statuses ? ["Status"] : []), ...columns.map((c) => c.head), "Date"]}>
            {docs.data.results.map((doc) => (
              <tr key={doc.id}>
                <Td className="font-mono text-xs">
                  {basePath ? (
                    <Link className="text-blue hover:underline" href={`${basePath}/${doc.id}`}>
                      {doc.number}
                    </Link>
                  ) : (
                    doc.number
                  )}
                </Td>
                {statuses && doc.status ? (
                  <Td>
                    <StatusBadge status={doc.status} label={doc.status_label ?? doc.status} />
                  </Td>
                ) : null}
                {columns.map((c) => (
                  <Td key={c.head}>{c.cell(doc)}</Td>
                ))}
                <Td className="whitespace-nowrap text-xs">{formatDateTime(doc.created_at ?? doc.received_at ?? null)}</Td>
              </tr>
            ))}
          </Table>
          <Pager page={page} count={docs.data.count} onChange={setPage} />
        </>
      )}
    </Card>
  );
}
