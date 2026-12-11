"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import Link from "next/link";

import { Pager, usePageInRange } from "@/components/erp/pager";
import { BackLink, StatusBadge } from "@/components/inventory/parts";
import { Card, EmptyState, ErrorNotice, Field, Loading, PageHeader, Select, Table, Td } from "@/components/ui";
import { api, type Paginated } from "@/lib/api";
import type { PickList } from "@/lib/delivery";
import { formatDateTime } from "@/lib/permissions";
import { useUrlPage, useUrlState } from "@/lib/url-state";

export default function PickListsPage() {
  const [status, setStatus] = useUrlState("status", "open");
  const [page, setPage] = useUrlPage();
  const params: Record<string, string> = { page: String(page) };
  if (status) params.status = status;
  const lists = useQuery({ placeholderData: keepPreviousData,
    queryKey: ["pick-lists", params],
    queryFn: () => api<Paginated<PickList>>("/pick-lists/", { params }),
    refetchInterval: 30_000,
  });
  usePageInRange(lists, page, setPage);
  return (
    <>
      <BackLink href="/erp/deliveries">Deliveries</BackLink>
      <PageHeader title="Pick lists" description="What to take off the shelves for paid delivery orders, by location. Start one from the delivery day plan." />
      <Card>
        <div className="mb-4 max-w-xs">
          <Field label="Status" htmlFor="pl-status">
            <Select
              id="pl-status"
              value={status}
              onChange={(e) => {
                setStatus(e.target.value);
                setPage(1);
              }}
            >
              <option value="">Any status</option>
              <option value="open">To pick</option>
              <option value="picked">Picked</option>
              <option value="cancelled">Cancelled</option>
            </Select>
          </Field>
        </div>
        {lists.isPending ? (
          <Loading />
        ) : lists.error ? (
          <ErrorNotice error={lists.error} />
        ) : lists.data.results.length === 0 ? (
          <EmptyState>No pick lists match.</EmptyState>
        ) : (
          <>
            <Table stale={lists.isPlaceholderData} head={["Pick list", "Status", "Order", "Customer", "Warehouse", "Lines", "Created", "Picked"]}>
              {lists.data.results.map((p) => (
                <tr key={p.id}>
                  <Td className="font-mono text-xs">
                    <Link className="text-blue hover:underline" href={`/erp/pick-lists/${p.id}`}>
                      {p.number}
                    </Link>
                  </Td>
                  <Td>
                    <StatusBadge status={p.status} label={p.status_label} />
                  </Td>
                  <Td className="font-mono text-xs">{p.order_number}</Td>
                  <Td>
                    <bdi>{p.contact_name}</bdi>
                  </Td>
                  <Td>{p.warehouse_code}</Td>
                  <Td>{p.lines.length}</Td>
                  <Td className="whitespace-nowrap text-xs">{formatDateTime(p.created_at)}</Td>
                  <Td className="whitespace-nowrap text-xs">{formatDateTime(p.picked_at)}</Td>
                </tr>
              ))}
            </Table>
            <Pager page={page} count={lists.data.count} onChange={setPage} />
          </>
        )}
      </Card>
    </>
  );
}
