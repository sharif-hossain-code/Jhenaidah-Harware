"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useParams } from "next/navigation";

import { BackLink, Facts, StatusBadge } from "@/components/inventory/parts";
import { SaleReceipt } from "@/components/pos/receipt";
import { Card, ErrorNotice, Loading, PageHeader, Table, Td } from "@/components/ui";
import { api } from "@/lib/api";
import { formatPrice, formatQuantity } from "@/lib/decimal";
import { formatDateTime } from "@/lib/permissions";
import { methodLabel, type Sale } from "@/lib/pos";

export default function SalePage() {
  const { id } = useParams<{ id: string }>();
  const sale = useQuery({ queryKey: ["sales", id], queryFn: () => api<Sale>(`/sales/${id}/`) });
  if (sale.isPending) return <Loading />;
  if (sale.error) return <ErrorNotice error={sale.error} />;
  const s = sale.data;
  const showCost = s.lines.some((l) => l.cost_value !== undefined);
  return (
    <>
      <BackLink href="/erp/sales">Sales</BackLink>
      <PageHeader
        title={s.number ? `Sale ${s.number}` : "Suspended sale"}
        actions={
          <div className="flex items-center gap-3">
            <StatusBadge status={s.status} label={s.status_label} />
            {s.status === "completed" ? (
              <Link href={`/pos/receipts/${s.id}`} className="text-sm text-blue hover:underline">
                Reprint receipt
              </Link>
            ) : null}
          </div>
        }
      />
      <div className="grid grid-cols-[minmax(0,1fr)] gap-4 xl:grid-cols-[minmax(0,1fr)_auto]">
        <div className="space-y-4">
          <Card>
            <Facts
              items={[
                ["Branch", `${s.branch_code} · ${s.branch_name}`],
                ["Till / session", `${s.register_code ?? "—"} · ${s.session_number ?? "—"}`],
                ["Customer", s.customer_name ? `${s.customer_name}${s.customer_code ? ` (${s.customer_code})` : ""}` : "Walk-in"],
                ["Prices", s.price_type],
                ["Cashier", s.completed_by ?? s.created_by ?? "—"],
                ["Completed", formatDateTime(s.completed_at)],
                ["Discount approved by", s.discount_approved_by ?? "—"],
                ...(s.status === "voided" ? ([["Voided", `${formatDateTime(s.voided_at)} by ${s.voided_by}: ${s.void_reason}`]] as [string, string][]) : []),
              ]}
            />
          </Card>
          <Card title="Items">
            <Table head={["SKU", "Item", "Quantity", "Price", "Discount", "Total", "Returned", ...(showCost ? ["Cost"] : [])]}>
              {s.lines.map((l) => (
                <tr key={l.id}>
                  <Td className="font-mono text-xs">{l.sku}</Td>
                  <Td>
                    {l.item_name}
                    {l.serials.length ? <span className="block text-xs text-muted">S/N {l.serials.join(", ")}</span> : null}
                  </Td>
                  <Td>
                    {formatQuantity(l.quantity)} <span className="text-xs text-muted">{l.unit_code}</span>
                  </Td>
                  <Td>{formatPrice(l.unit_price)}</Td>
                  <Td>{l.discount_amount}</Td>
                  <Td className="font-medium">{l.line_total}</Td>
                  <Td>{formatQuantity(l.returned_quantity)}</Td>
                  {showCost ? <Td>{formatPrice(l.cost_value)}</Td> : null}
                </tr>
              ))}
            </Table>
            <p className="mt-4 text-right text-sm">
              Subtotal {s.subtotal} · discount {s.discount_total} · <span className="font-semibold">total {s.total} {s.currency}</span> · refunded {s.refunded_total}
            </p>
          </Card>
          {s.payments.length ? (
            <Card title="Payments">
              <Table head={["Method", "Amount", "Tendered", "Change", "Reference"]}>
                {s.payments.map((p) => (
                  <tr key={p.id}>
                    <Td>{methodLabel(p.method)}</Td>
                    <Td>{p.amount}</Td>
                    <Td>{p.tendered}</Td>
                    <Td>{p.change}</Td>
                    <Td className="font-mono text-xs">{p.reference || "—"}</Td>
                  </tr>
                ))}
              </Table>
            </Card>
          ) : null}
          {s.returns.length ? (
            <Card title="Returns">
              <Table head={["Return", "Refund", "Method", "Date"]}>
                {s.returns.map((r) => (
                  <tr key={r.id}>
                    <Td className="font-mono text-xs">
                      <Link className="text-blue hover:underline" href={`/erp/sale-returns?search=${r.number}&pending=0`}>
                        {r.number}
                      </Link>
                    </Td>
                    <Td>{r.refund_total}</Td>
                    <Td>{methodLabel(r.refund_method)}</Td>
                    <Td className="text-xs">{formatDateTime(r.created_at)}</Td>
                  </tr>
                ))}
              </Table>
            </Card>
          ) : null}
        </div>
        {s.status === "completed" ? (
          <div className="hidden xl:block">
            <SaleReceipt sale={s} />
          </div>
        ) : null}
      </div>
    </>
  );
}
