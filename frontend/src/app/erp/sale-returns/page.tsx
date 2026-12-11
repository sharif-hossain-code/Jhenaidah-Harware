"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { Suspense } from "react";

import { Pager, usePageInRange } from "@/components/erp/pager";
import { StatusBadge } from "@/components/inventory/parts";
import {
  Button,
  Card,
  EmptyState,
  ErrorNotice,
  Field,
  Input,
  Loading,
  PageHeader,
  Table,
  Td,
} from "@/components/ui";
import { api, type Paginated } from "@/lib/api";
import { formatQuantity } from "@/lib/decimal";
import { useWarehouses } from "@/lib/inventory";
import { canInWarehouse, formatDateTime } from "@/lib/permissions";
import type { SalesInvoiceDetail } from "@/lib/orders";
import type { SaleReturn } from "@/lib/pos";
import { useMe } from "@/lib/session";
import { useUrlPage, useUrlState, useUrlText } from "@/lib/url-state";

export default function SaleReturnsPage() {
  return (
    <Suspense fallback={<Loading />}>
      <Returns />
    </Suspense>
  );
}

function Returns() {
  const { data: me } = useMe();
  const warehouses = useWarehouses();
  const client = useQueryClient();
  const [search, setSearch] = useUrlText("search");
  // Waiting-for-inspection only, unless the link (or the user) says otherwise.
  const [pendingParam, setPendingParam] = useUrlState("pending", "1");
  const pending = pendingParam === "1";
  const setPending = (on: boolean) => setPendingParam(on ? "1" : "0");
  const [page, setPage] = useUrlPage();
  const params: Record<string, string> = { page: String(page) };
  if (search.trim()) params.search = search.trim();
  if (pending) params.pending = "true";
  const returns = useQuery({ placeholderData: keepPreviousData,
    queryKey: ["sale-returns", params],
    queryFn: () => api<Paginated<SaleReturn>>("/sale-returns/", { params }),
  });
  usePageInRange(returns, page, setPage);
  const inspect = useMutation({
    mutationFn: ({
      ret,
      line,
      disposition,
    }: {
      ret: string;
      line: string;
      disposition: string;
    }) =>
      api<SaleReturn>(`/sale-returns/${ret}/disposition/`, {
        method: "POST",
        body: { line, disposition },
      }),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["sale-returns"] });
      client.invalidateQueries({ queryKey: ["stock-levels"] });
    },
  });
  const canInspect = (warehouseId: string) =>
    canInWarehouse(
      me,
      "inventory.approve",
      (warehouses.data ?? []).find((w) => w.id === warehouseId),
    );

  return (
    <>
      <PageHeader
        title="Customer returns"
        description="Returned goods wait in quarantine, out of sellable stock, until someone with stock approval puts them back on the shelf or marks them damaged."
      />
      <Card>
        <div className="mb-4 flex flex-wrap items-end gap-3">
          <Field label="Return or invoice number" htmlFor="ret-search">
            <Input
              id="ret-search"
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
            />
          </Field>
          <label className="flex items-center gap-2 pb-2 text-sm">
            <input
              type="checkbox"
              checked={pending}
              onChange={(e) => {
                setPending(e.target.checked);
                setPage(1);
              }}
            />
            Waiting for inspection only
          </label>
        </div>
        <ErrorNotice error={inspect.error} />
        {returns.isPending ? (
          <Loading />
        ) : returns.error ? (
          <ErrorNotice error={returns.error} />
        ) : returns.data.results.length === 0 ? (
          <EmptyState>No returns match.</EmptyState>
        ) : (
          <>
            <div aria-busy={returns.isPlaceholderData} className="space-y-4 transition-opacity duration-150 aria-busy:opacity-60">
              {returns.data.results.map((r) => (
                <section
                  key={r.id}
                  className="rounded-md border border-border p-4"
                  aria-label={`Return ${r.number}`}
                >
                  <div className="mb-2 flex flex-wrap items-baseline justify-between gap-2">
                    <p>
                      <span className="font-mono text-sm font-semibold">
                        {r.number}
                      </span>{" "}
                      for{" "}
                      <span className="font-mono text-sm">{r.sale_number}</span>{" "}
                      · {r.customer_name || "Walk-in"} · {r.reason}
                    </p>
                    <p className="text-sm text-muted">
                      Refund {r.refund_total} by {r.refund_method_label} ·
                      approved by {r.approved_by} ·{" "}
                      {formatDateTime(r.created_at)}
                    </p>
                  </div>
                  <Table head={["Item", "Quantity", "Refunded", "Status", ""]}>
                    {r.lines.map((l) => (
                      <tr key={l.id}>
                        <Td>
                          {l.item_name}{" "}
                          <span className="font-mono text-xs text-muted">
                            {l.sku}
                          </span>
                        </Td>
                        <Td>
                          {formatQuantity(l.quantity)} {l.unit_code}
                        </Td>
                        <Td>{l.amount}</Td>
                        <Td>
                          <StatusBadge
                            status={l.disposition}
                            label={l.disposition_label}
                          />
                          {l.disposition_by ? (
                            <span className="block text-xs text-muted">
                              {l.disposition_by}
                            </span>
                          ) : null}
                        </Td>
                        <Td className="text-right">
                          {l.disposition === "pending" &&
                          canInspect(r.warehouse) ? (
                            <span className="inline-flex gap-2">
                              <Button
                                variant="secondary"
                                disabled={inspect.isPending}
                                onClick={() =>
                                  inspect.mutate({
                                    ret: r.id,
                                    line: l.id,
                                    disposition: "restocked",
                                  })
                                }
                              >
                                Back to stock
                              </Button>
                              <Button
                                variant="ghost"
                                disabled={inspect.isPending}
                                onClick={() =>
                                  inspect.mutate({
                                    ret: r.id,
                                    line: l.id,
                                    disposition: "damaged",
                                  })
                                }
                              >
                                Damaged
                              </Button>
                            </span>
                          ) : null}
                        </Td>
                      </tr>
                    ))}
                  </Table>
                </section>
              ))}
            </div>
            <Pager page={page} count={returns.data.count} onChange={setPage} />
          </>
        )}
      </Card>
      <div className="mt-6">
        <Card title="Credit notes waiting for inspection">
          <PendingCreditNotes />
        </Card>
      </div>
    </>
  );
}

/** Invoices whose credit notes took goods back that nobody has inspected yet. */
function PendingCreditNotes() {
  const invoices = useQuery({
    queryKey: ["sales-invoices", "credit-pending"],
    queryFn: () =>
      api<Paginated<SalesInvoiceDetail>>("/sales-invoices/", {
        params: { credit_pending: "true" },
      }),
  });
  if (invoices.isPending) return <Loading />;
  if (invoices.error) return <ErrorNotice error={invoices.error} />;
  if (invoices.data.results.length === 0)
    return <EmptyState>Nothing waiting.</EmptyState>;
  return (
    <Table head={["Invoice", "Customer", "Waiting"]}>
      {invoices.data.results.map((inv) => (
        <tr key={inv.id}>
          <Td className="font-mono text-xs">
            <Link
              className="text-blue hover:underline"
              href={`/erp/sales-invoices/${inv.id}`}
            >
              {inv.number}
            </Link>
          </Td>
          <Td>{inv.customer_name}</Td>
          <Td>
            {inv.credit_notes
              .flatMap((n) =>
                n.lines.filter((l) => l.disposition === "pending"),
              )
              .map((l) => `${formatQuantity(l.quantity)} × ${l.description}`)
              .join(", ")}
          </Td>
        </tr>
      ))}
    </Table>
  );
}
