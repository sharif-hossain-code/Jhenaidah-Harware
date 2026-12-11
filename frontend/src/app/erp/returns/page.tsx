"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import Link from "next/link";

import { Pager, usePageInRange } from "@/components/erp/pager";
import { StatusBadge } from "@/components/inventory/parts";
import {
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
import { formatPrice } from "@/lib/decimal";
import { formatDateTime } from "@/lib/permissions";
import { RETURN_STATUSES, type ReturnRequest } from "@/lib/returns";
import { useUrlPage, useUrlState, useUrlText } from "@/lib/url-state";

export default function ReturnsPage() {
  const [status, setStatus] = useUrlState("status", "open");
  const [search, setSearch] = useUrlText("q");
  const [page, setPage] = useUrlPage();
  const params: Record<string, string> = { page: String(page) };
  if (status) params.status = status;
  if (search.trim()) params.search = search.trim();
  const returns = useQuery({ placeholderData: keepPreviousData,
    queryKey: ["return-requests", params],
    queryFn: () =>
      api<Paginated<ReturnRequest>>("/return-requests/", { params }),
  });
  usePageInRange(returns, page, setPage);
  return (
    <>
      <PageHeader
        title="Online returns"
        description="Customers ask to return goods from an online order. A manager authorises it, the goods come back into quarantine, someone with stock approval inspects them, and the refund goes back through the payment provider. Start a return from the online order."
      />
      <Card>
        <div className="mb-4 flex flex-wrap items-end gap-3">
          <Field label="Status" htmlFor="returns-status">
            <Select
              id="returns-status"
              value={status}
              onChange={(e) => {
                setStatus(e.target.value);
                setPage(1);
              }}
            >
              <option value="">All</option>
              {RETURN_STATUSES.map(([v, label]) => (
                <option key={v} value={v}>
                  {label}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Return, order or customer" htmlFor="returns-search">
            <Input
              id="returns-search"
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
            />
          </Field>
        </div>
        {returns.isPending ? (
          <Loading />
        ) : returns.error ? (
          <ErrorNotice error={returns.error} />
        ) : returns.data.results.length === 0 ? (
          <EmptyState>No returns match.</EmptyState>
        ) : (
          <>
            <Table stale={returns.isPlaceholderData}
              head={[
                "Return",
                "Order",
                "Customer",
                "Reason",
                "Status",
                "Value",
                "Asked",
              ]}
            >
              {returns.data.results.map((r) => (
                <tr key={r.id}>
                  <Td className="font-mono text-xs">
                    <Link
                      className="text-blue hover:underline"
                      href={`/erp/returns/${r.id}`}
                    >
                      {r.number}
                    </Link>
                  </Td>
                  <Td className="font-mono text-xs">{r.order_number}</Td>
                  <Td>{r.customer_name}</Td>
                  <Td>{r.reason_label}</Td>
                  <Td>
                    <StatusBadge status={r.status} label={r.status_label} />
                  </Td>
                  <Td>{formatPrice(r.total)}</Td>
                  <Td className="whitespace-nowrap text-xs">
                    {formatDateTime(r.created_at)}
                  </Td>
                </tr>
              ))}
            </Table>
            <Pager page={page} count={returns.data.count} onChange={setPage} />
          </>
        )}
      </Card>
    </>
  );
}
