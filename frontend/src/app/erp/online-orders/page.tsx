"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import Link from "next/link";

import { Pager, usePageInRange } from "@/components/erp/pager";
import { StatusBadge } from "@/components/inventory/parts";
import { Card, EmptyState, ErrorNotice, Field, Input, Loading, PageHeader, Select, Table, Td } from "@/components/ui";
import { api, type Paginated } from "@/lib/api";
import { useBranches } from "@/lib/catalog";
import { formatPrice } from "@/lib/decimal";
import type { OnlineOrderRow } from "@/lib/online-orders";
import { canOrganizationWide, formatDateTime } from "@/lib/permissions";
import { useMe } from "@/lib/session";
import { useUrlPage, useUrlState, useUrlText } from "@/lib/url-state";

export default function OnlineOrdersPage() {
  const { data: me } = useMe();
  const branches = useBranches();
  const [branch, setBranch] = useUrlState("branch");
  const [status, setStatus] = useUrlState("status");
  const [fulfilment, setFulfilment] = useUrlState("fulfilment");
  const [search, setSearch] = useUrlText("q");
  const [page, setPage] = useUrlPage();
  const params: Record<string, string> = { page: String(page) };
  if (branch) params.branch = branch;
  if (status) params.status = status;
  if (fulfilment) params.fulfilment_status = fulfilment;
  if (search.trim()) params.search = search.trim();
  const orders = useQuery({ placeholderData: keepPreviousData,
    queryKey: ["online-orders", params],
    queryFn: () => api<Paginated<OnlineOrderRow>>("/online-orders/", { params }),
    refetchInterval: 30_000,
  });
  usePageInRange(orders, page, setPage);
  const reset = <T,>(fn: (v: T) => void) => (v: T) => {
    fn(v);
    setPage(1);
  };

  return (
    <>
      <PageHeader
        title="Online orders"
        description="Orders from the online store. Paid pickup orders are prepared, marked ready, then handed over; stock is reserved from the moment the order is placed."
        actions={
          canOrganizationWide(me, "ecommerce.manage") ? (
            <Link href="/erp/store-settings" className="rounded-md border border-border bg-surface px-3.5 py-2 text-sm font-medium hover:bg-background">
              Store settings
            </Link>
          ) : null
        }
      />
      <Card>
        <div className="mb-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4 lg:items-end">
          <Field label="Branch" htmlFor="oo-branch">
            <Select id="oo-branch" value={branch} onChange={(e) => reset(setBranch)(e.target.value)}>
              <option value="">All branches</option>
              {(branches.data ?? []).map((b) => (
                <option key={b.id} value={b.id}>
                  {b.code} · {b.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Status" htmlFor="oo-status">
            <Select id="oo-status" value={status} onChange={(e) => reset(setStatus)(e.target.value)}>
              <option value="">Any status</option>
              <option value="pending_payment">Waiting for payment</option>
              <option value="confirmed">Confirmed</option>
              <option value="completed">Completed</option>
              <option value="cancelled">Cancelled</option>
              <option value="expired">Expired</option>
            </Select>
          </Field>
          <Field label="Fulfilment" htmlFor="oo-fulfilment">
            <Select id="oo-fulfilment" value={fulfilment} onChange={(e) => reset(setFulfilment)(e.target.value)}>
              <option value="">Any</option>
              <option value="unfulfilled">To prepare</option>
              <option value="ready_for_pickup">Ready for pickup</option>
              <option value="fulfilled">Handed over</option>
            </Select>
          </Field>
          <Field label="Order, name, phone or email" htmlFor="oo-search">
            <Input id="oo-search" value={search} onChange={(e) => reset(setSearch)(e.target.value)} />
          </Field>
        </div>
        {orders.isPending ? (
          <Loading />
        ) : orders.error ? (
          <ErrorNotice error={orders.error} />
        ) : orders.data.results.length === 0 ? (
          <EmptyState>No online orders match.</EmptyState>
        ) : (
          <>
            <Table stale={orders.isPlaceholderData} head={["Order", "Status", "Payment", "Fulfilment", "Method", "Branch / warehouse", "Customer", "Total", "Placed"]}>
              {orders.data.results.map((o) => (
                <tr key={o.id}>
                  <Td className="font-mono text-xs">
                    <Link className="text-blue hover:underline" href={`/erp/online-orders/${o.id}`}>
                      {o.number}
                    </Link>
                  </Td>
                  <Td>
                    <StatusBadge status={o.status} label={o.status_label} />
                  </Td>
                  <Td>
                    <StatusBadge status={o.payment_status} label={o.payment_status_label} />
                  </Td>
                  <Td>
                    <StatusBadge status={o.fulfilment_status} label={o.fulfilment_status_label} />
                  </Td>
                  <Td className="capitalize">{o.fulfilment_method}</Td>
                  <Td className="text-xs">
                    {o.branch_code} · {o.warehouse_code}
                  </Td>
                  <Td>
                    {o.contact_name}
                    <span className="block text-xs text-muted">{o.contact_phone}</span>
                  </Td>
                  <Td className="font-medium">
                    {o.currency} {formatPrice(o.total)}
                  </Td>
                  <Td className="whitespace-nowrap text-xs">{formatDateTime(o.created_at)}</Td>
                </tr>
              ))}
            </Table>
            <Pager page={page} count={orders.data.count} onChange={setPage} />
          </>
        )}
      </Card>
    </>
  );
}
