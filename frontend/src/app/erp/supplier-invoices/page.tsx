"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";

import { Pager, usePageInRange } from "@/components/erp/pager";
import { StatusBadge } from "@/components/inventory/parts";
import { Button, Card, EmptyState, ErrorNotice, Field, Loading, PageHeader, Select, Table, Td } from "@/components/ui";
import { api, type Paginated } from "@/lib/api";
import { formatPrice } from "@/lib/decimal";
import { type SupplierInvoice } from "@/lib/inventory";
import { canAnywhere } from "@/lib/permissions";
import { useMe } from "@/lib/session";
import { useUrlPage, useUrlState } from "@/lib/url-state";

export default function SupplierInvoicesPage() {
  const { data: me } = useMe();
  const client = useQueryClient();
  const [status, setStatus] = useUrlState("status");
  const [page, setPage] = useUrlPage();
  const params: Record<string, string> = { page: String(page) };
  if (status) params.status = status;
  const invoices = useQuery({ placeholderData: keepPreviousData, queryKey: ["supplier-invoices", params], queryFn: () => api<Paginated<SupplierInvoice>>("/supplier-invoices/", { params }) });
  usePageInRange(invoices, page, setPage);
  const step = useMutation({
    mutationFn: ({ id, name }: { id: string; name: string }) => api(`/supplier-invoices/${id}/${name}/`, { method: "POST" }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["supplier-invoices"] }),
  });
  const canApprove = canAnywhere(me, "purchasing.approve");
  return (
    <>
      <PageHeader
        title="Supplier invoices"
        description="Bills from suppliers, matched to their purchase order and goods received. Record a new invoice from its purchase order. Payment comes with accounting in a later phase."
      />
      <Card>
        <div className="mb-4 max-w-xs">
          <Field label="Match" htmlFor="inv-status">
            <Select id="inv-status" value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}>
              <option value="">All</option>
              <option value="mismatch">Does not match</option>
              <option value="matched">Matched</option>
              <option value="accepted">Accepted with differences</option>
              <option value="cancelled">Cancelled</option>
            </Select>
          </Field>
        </div>
        <ErrorNotice error={step.error} />
        {invoices.isPending ? (
          <Loading />
        ) : invoices.error ? (
          <ErrorNotice error={invoices.error} />
        ) : invoices.data.results.length === 0 ? (
          <EmptyState>No supplier invoices.</EmptyState>
        ) : (
          <>
            <Table stale={invoices.isPlaceholderData} head={["Number", "Supplier", "Invoice", "Order", "Total", "Match", ""]}>
              {invoices.data.results.map((inv) => (
                <tr key={inv.id}>
                  <Td className="font-mono text-xs">{inv.number}</Td>
                  <Td>{inv.supplier_name}</Td>
                  <Td>
                    {inv.supplier_invoice_number}
                    <span className="block text-xs text-muted">{inv.invoice_date}</span>
                  </Td>
                  <Td>
                    <Link className="font-mono text-xs text-blue hover:underline" href={`/erp/purchase-orders/${inv.purchase_order}`}>
                      {inv.order_number}
                    </Link>
                  </Td>
                  <Td>
                    {formatPrice(inv.total)} {inv.currency}
                  </Td>
                  <Td>
                    <StatusBadge status={inv.status} label={inv.status_label} />
                    {inv.mismatches.map((m) => (
                      <span key={`${m.sku}-${m.kind}`} className="block text-xs text-danger">
                        {m.sku}: {m.message}
                      </span>
                    ))}
                  </Td>
                  <Td className="text-right">
                    {inv.status === "mismatch" && canApprove ? (
                      <Button variant="secondary" onClick={() => step.mutate({ id: inv.id, name: "accept" })}>
                        Accept differences
                      </Button>
                    ) : null}
                  </Td>
                </tr>
              ))}
            </Table>
            <Pager page={page} count={invoices.data.count} onChange={setPage} />
          </>
        )}
      </Card>
    </>
  );
}
