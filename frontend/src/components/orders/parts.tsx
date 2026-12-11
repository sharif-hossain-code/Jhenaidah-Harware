"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState, type ReactNode } from "react";

import { Pager, usePageInRange } from "@/components/erp/pager";
import { StatusBadge } from "@/components/inventory/parts";
import { Badge, Card, EmptyState, ErrorNotice, Field, Input, Loading, Select, Table, Td } from "@/components/ui";
import { api, type Paginated } from "@/lib/api";
import { PRICE_SOURCES } from "@/lib/catalog";
import { formatPrice, formatQuantity } from "@/lib/decimal";
import type { DocumentLine } from "@/lib/orders";
import { formatDateTime } from "@/lib/permissions";
import type { Customer } from "@/lib/types";
import { useUrlPage, useUrlState, useUrlText } from "@/lib/url-state";

type Doc = { id: string; number: string; status: string; status_label: string; customer_name: string; branch_code: string; total: string; currency: string; created_at: string; project_name: string };

/** A paged list of quotations or sales orders, filtered by status and searched by number, customer or project. */
export function SalesDocumentList<T extends Doc>({
  path,
  basePath,
  statuses,
  empty,
  customer,
  extra,
}: {
  path: string;
  basePath: string;
  statuses: [string, string][];
  empty: string;
  customer?: string;
  extra?: { head: string; cell: (doc: T) => ReactNode };
}) {
  const [status, setStatus] = useUrlState("status");
  const [search, setSearch] = useUrlText("q");
  const [page, setPage] = useUrlPage();
  const params: Record<string, string> = { page: String(page) };
  if (status) params.status = status;
  if (search.trim()) params.search = search.trim();
  if (customer) params.customer = customer;
  const docs = useQuery({ placeholderData: keepPreviousData, queryKey: [path.replaceAll("/", ""), params], queryFn: () => api<Paginated<T>>(path, { params }) });
  usePageInRange(docs, page, setPage);
  const id = path.replaceAll("/", "");
  return (
    <Card>
      <div className="mb-4 grid gap-3 sm:grid-cols-2 sm:items-end">
        <Field label="Status" htmlFor={`${id}-status`}>
          <Select id={`${id}-status`} value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}>
            <option value="">All</option>
            {statuses.map(([v, l]) => (
              <option key={v} value={v}>
                {l}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Search" htmlFor={`${id}-search`}>
          <Input id={`${id}-search`} placeholder="Number, customer or project" value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} />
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
          <Table stale={docs.isPlaceholderData} head={["Number", "Status", "Customer", "Branch", ...(extra ? [extra.head] : []), "Total", "Created"]}>
            {docs.data.results.map((d) => (
              <tr key={d.id}>
                <Td className="font-mono text-xs">
                  <Link className="text-blue hover:underline" href={`${basePath}/${d.id}`}>
                    {d.number}
                  </Link>
                </Td>
                <Td>
                  <StatusBadge status={d.status} label={d.status_label} />
                </Td>
                <Td>
                  {d.customer_name}
                  {d.project_name ? <span className="block text-xs text-muted">{d.project_name}</span> : null}
                </Td>
                <Td className="font-mono text-xs">{d.branch_code}</Td>
                {extra ? <Td>{extra.cell(d)}</Td> : null}
                <Td className="whitespace-nowrap">
                  {formatPrice(d.total)} {d.currency}
                </Td>
                <Td className="whitespace-nowrap text-xs">{formatDateTime(d.created_at)}</Td>
              </tr>
            ))}
          </Table>
          <Pager page={page} count={docs.data.count} onChange={setPage} />
        </>
      )}
    </Card>
  );
}

/** Priced lines as the backend stored them: the price source and any discount stay visible. */
export function LinesTable<L extends DocumentLine>({ lines, currency, extra }: { lines: L[]; currency: string; extra?: { head: string; cell: (line: L) => ReactNode }[] }) {
  return (
    <Table head={["#", "Item", "Quantity", `Unit price (${currency})`, "Discount", "Price from", ...(extra ?? []).map((e) => e.head), "Line total"]}>
      {lines.map((l) => (
        <tr key={l.id}>
          <Td className="text-xs text-muted">{l.line_no}</Td>
          <Td>
            {l.description}
            <span className="block font-mono text-xs text-muted">{l.sku}</span>
          </Td>
          <Td className="whitespace-nowrap">
            {formatQuantity(l.quantity)} {l.unit_code}
          </Td>
          <Td>{formatPrice(l.unit_price)}</Td>
          <Td>{Number(l.discount_percent) > 0 ? `${formatQuantity(l.discount_percent)} %` : "—"}</Td>
          <Td className="text-xs">
            {PRICE_SOURCES[l.price_source] ?? l.price_source}
            {l.price_list_code ? <span className="block font-mono">{l.price_list_code}</span> : null}
          </Td>
          {(extra ?? []).map((e) => (
            <Td key={e.head}>{e.cell(l)}</Td>
          ))}
          <Td className="whitespace-nowrap font-medium">{formatPrice(l.line_total)}</Td>
        </tr>
      ))}
    </Table>
  );
}

export function Totals({ doc }: { doc: { subtotal: string; discount_total: string; total: string; currency: string } }) {
  return (
    <dl className="mt-4 ml-auto grid max-w-xs grid-cols-2 gap-1 text-sm">
      <dt className="text-muted">List amount</dt>
      <dd className="text-right">{formatPrice(doc.subtotal)}</dd>
      <dt className="text-muted">Discount</dt>
      <dd className="text-right">{formatPrice(doc.discount_total)}</dd>
      <dt className="font-semibold">Total</dt>
      <dd className="text-right font-semibold" data-testid="document-total">
        {formatPrice(doc.total)} {doc.currency}
      </dd>
    </dl>
  );
}

/** Choose a customer by typing part of the code, name or phone. */
export function CustomerSelect({ id, value, onChange }: { id: string; value: string; onChange: (customer: Customer | null) => void }) {
  const [search, setSearch] = useState("");
  const customers = useQuery({
    queryKey: ["customers", "pick", search],
    queryFn: () => api<Paginated<Customer>>("/customers/", { params: { search, is_active: "true" } }).then((p) => p.results),
  });
  return (
    <div className="grid gap-2">
      <Field label="Customer" htmlFor={id}>
        <Select id={id} value={value} onChange={(e) => onChange(customers.data?.find((c) => c.id === e.target.value) ?? null)}>
          <option value="">Choose…</option>
          {(customers.data ?? []).map((c) => (
            <option key={c.id} value={c.id}>
              {c.code} · {c.name}
            </option>
          ))}
        </Select>
      </Field>
      <Input aria-label="Find customer" placeholder="Find by code, name or phone" value={search} onChange={(e) => setSearch(e.target.value)} />
    </div>
  );
}

export function CreditFigures({ credit }: { credit: { credit_limit: string; exposure: string; available: string; overdue: string; on_hold: boolean; hold_reason: string } }) {
  return (
    <div className="grid gap-2 text-sm sm:grid-cols-4">
      <Figure label="Credit limit" value={formatPrice(credit.credit_limit)} />
      <Figure label="Exposure" value={formatPrice(credit.exposure)} />
      <Figure label="Available" value={formatPrice(credit.available)} tone={Number(credit.available) < 0 ? "danger" : undefined} />
      <Figure label="Overdue" value={formatPrice(credit.overdue)} tone={Number(credit.overdue) > 0 ? "danger" : undefined} />
      {credit.on_hold ? (
        <p className="sm:col-span-4">
          <Badge tone="danger">On credit hold</Badge> {credit.hold_reason}
        </p>
      ) : null}
    </div>
  );
}

function Figure({ label, value, tone }: { label: string; value: string; tone?: "danger" }) {
  return (
    <div className="rounded-md border border-border p-3">
      <div className="text-xs uppercase tracking-wide text-muted">{label}</div>
      <div className={tone === "danger" ? "text-lg font-semibold text-danger" : "text-lg font-semibold"} data-testid={`credit-${label.toLowerCase().replace(/ /g, "-")}`}>
        {value}
      </div>
    </div>
  );
}
