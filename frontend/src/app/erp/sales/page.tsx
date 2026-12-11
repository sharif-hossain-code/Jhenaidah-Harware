"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import Link from "next/link";

import { Pager, usePageInRange } from "@/components/erp/pager";
import { StatusBadge } from "@/components/inventory/parts";
import { Card, EmptyState, ErrorNotice, Field, Input, Loading, PageHeader, Select, Table, Td } from "@/components/ui";
import { api, type Paginated } from "@/lib/api";
import { useBranches } from "@/lib/catalog";
import { canAnywhere, formatDateTime } from "@/lib/permissions";
import type { SaleListRow } from "@/lib/pos";
import { useMe } from "@/lib/session";
import { useUrlPage, useUrlState, useUrlText } from "@/lib/url-state";

export default function SalesPage() {
  const { data: me } = useMe();
  const branches = useBranches();
  const [branch, setBranch] = useUrlState("branch");
  const [status, setStatus] = useUrlState("status");
  const [search, setSearch] = useUrlText("q");
  const [from, setFrom] = useUrlState("from");
  const [to, setTo] = useUrlState("to");
  const [page, setPage] = useUrlPage();
  const params: Record<string, string> = { page: String(page) };
  if (branch) params.branch = branch;
  if (status) params.status = status;
  if (search.trim()) params.search = search.trim();
  if (from) params.date_from = from;
  if (to) params.date_to = to;
  const sales = useQuery({ placeholderData: keepPreviousData, queryKey: ["sales", params], queryFn: () => api<Paginated<SaleListRow>>("/sales/", { params }) });
  usePageInRange(sales, page, setPage);
  const reset = <T,>(fn: (v: T) => void) => (v: T) => {
    fn(v);
    setPage(1);
  };

  return (
    <>
      <PageHeader
        title="Sales"
        description="Completed and voided sales with their invoice numbers. Open one to see payments, returns and the receipt."
        actions={
          canAnywhere(me, "sales.create") ? (
            <Link href="/pos" className="rounded-md bg-blue px-3.5 py-2 text-sm font-medium text-white hover:bg-navy">
              Open the till
            </Link>
          ) : null
        }
      />
      <Card>
        <div className="mb-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-5 lg:items-end">
          <Field label="Branch" htmlFor="sales-branch">
            <Select id="sales-branch" value={branch} onChange={(e) => reset(setBranch)(e.target.value)}>
              <option value="">All branches</option>
              {(branches.data ?? []).map((b) => (
                <option key={b.id} value={b.id}>
                  {b.code} · {b.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Status" htmlFor="sales-status">
            <Select id="sales-status" value={status} onChange={(e) => reset(setStatus)(e.target.value)}>
              <option value="">Completed and voided</option>
              <option value="completed">Completed</option>
              <option value="voided">Voided</option>
              <option value="suspended">Suspended</option>
            </Select>
          </Field>
          <Field label="Invoice or customer" htmlFor="sales-search">
            <Input id="sales-search" value={search} onChange={(e) => reset(setSearch)(e.target.value)} />
          </Field>
          <Field label="From" htmlFor="sales-from">
            <Input id="sales-from" type="date" value={from} onChange={(e) => reset(setFrom)(e.target.value)} />
          </Field>
          <Field label="To" htmlFor="sales-to">
            <Input id="sales-to" type="date" value={to} onChange={(e) => reset(setTo)(e.target.value)} />
          </Field>
        </div>
        {sales.isPending ? (
          <Loading />
        ) : sales.error ? (
          <ErrorNotice error={sales.error} />
        ) : sales.data.results.length === 0 ? (
          <EmptyState>No sales match.</EmptyState>
        ) : (
          <>
            <Table stale={sales.isPlaceholderData} head={["Invoice", "Status", "Branch / till", "Customer", "Items", "Total", "Discount", "Refunded", "Cashier", "Date"]}>
              {sales.data.results.map((s) => (
                <tr key={s.id}>
                  <Td className="font-mono text-xs">
                    <Link className="text-blue hover:underline" href={`/erp/sales/${s.id}`}>
                      {s.number || "Suspended"}
                    </Link>
                  </Td>
                  <Td>
                    <StatusBadge status={s.status} label={s.status_label} />
                  </Td>
                  <Td className="text-xs">
                    {s.branch_code} · {s.register_code ?? "—"}
                  </Td>
                  <Td>{s.customer_name || "Walk-in"}</Td>
                  <Td>{s.item_count}</Td>
                  <Td className="font-medium">{s.total}</Td>
                  <Td>{s.discount_total}</Td>
                  <Td>{s.refunded_total}</Td>
                  <Td>{s.created_by}</Td>
                  <Td className="whitespace-nowrap text-xs">{formatDateTime(s.completed_at ?? s.created_at)}</Td>
                </tr>
              ))}
            </Table>
            <Pager page={page} count={sales.data.count} onChange={setPage} />
          </>
        )}
      </Card>
    </>
  );
}
