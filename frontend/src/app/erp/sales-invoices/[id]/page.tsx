"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";

import { BackLink, Facts } from "@/components/inventory/parts";
import {
  Badge,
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
import { api } from "@/lib/api";
import { formatPrice, formatQuantity, isDecimal } from "@/lib/decimal";
import {
  creditNoteLines,
  type CreditNote,
  type SalesInvoiceDetail,
} from "@/lib/orders";
import { useWarehouses } from "@/lib/inventory";
import { canInBranch, canInWarehouse, formatDateTime } from "@/lib/permissions";
import { useMe } from "@/lib/session";

export default function SalesInvoicePage() {
  const { id } = useParams<{ id: string }>();
  const { data: me } = useMe();
  const invoice = useQuery({
    queryKey: ["sales-invoices", id],
    queryFn: () => api<SalesInvoiceDetail>(`/sales-invoices/${id}/`),
  });
  if (invoice.isPending) return <Loading />;
  if (invoice.error) return <ErrorNotice error={invoice.error} />;
  const inv = invoice.data;
  const open = inv.lines.some(
    (l) => Number(l.quantity) > Number(l.credited_quantity),
  );
  return (
    <>
      <BackLink href={`/erp/sales-orders/${inv.order}`}>
        Sales order {inv.order_number}
      </BackLink>
      <PageHeader
        title={`Invoice ${inv.number}`}
        description={`${inv.customer_name} · ${inv.branch_code} · dated ${inv.date}, due ${inv.due_date}`}
        actions={
          Number(inv.credited_total) > 0 ? (
            <Badge tone="info">
              Credited {formatPrice(inv.credited_total)}
            </Badge>
          ) : null
        }
      />
      <Facts
        items={[
          ["Total", `${formatPrice(inv.total)} ${inv.currency}`],
          ["Credited", formatPrice(inv.credited_total)],
          ["Issued by", inv.created_by_name],
          [
            "Order",
            <Link
              key="o"
              className="text-blue hover:underline"
              href={`/erp/sales-orders/${inv.order}`}
            >
              {inv.order_number}
            </Link>,
          ],
        ]}
      />
      <Card title="Lines">
        <Table
          head={["#", "Item", "Quantity", "Unit price", "Total", "Credited"]}
        >
          {inv.lines.map((l) => (
            <tr key={l.id}>
              <Td className="text-xs text-muted">{l.line_no}</Td>
              <Td>
                {l.description}
                <span className="block font-mono text-xs text-muted">
                  {l.sku}
                </span>
              </Td>
              <Td>
                {formatQuantity(l.quantity)} {l.unit_code}
              </Td>
              <Td>{formatPrice(l.unit_price)}</Td>
              <Td>{formatPrice(l.line_total)}</Td>
              <Td>
                {Number(l.credited_quantity) > 0
                  ? `${formatQuantity(l.credited_quantity)} (${formatPrice(l.credited_amount)})`
                  : "—"}
              </Td>
            </tr>
          ))}
        </Table>
      </Card>
      {open && canInBranch(me, "sales.refund", inv.branch) ? (
        <NewCreditNote invoice={inv} />
      ) : null}
      <div className="mt-6">
        <Card title="Credit notes">
          {inv.credit_notes.length === 0 ? (
            <EmptyState>No credit notes.</EmptyState>
          ) : (
            <CreditNotes invoice={inv} />
          )}
        </Card>
      </div>
    </>
  );
}

function CreditNotes({ invoice }: { invoice: SalesInvoiceDetail }) {
  const { data: me } = useMe();
  const warehouses = useWarehouses();
  const client = useQueryClient();
  const canInspect = canInWarehouse(
    me,
    "inventory.approve",
    (warehouses.data ?? []).find((w) => w.id === invoice.warehouse),
  );
  const inspect = useMutation({
    mutationFn: ({
      line,
      disposition,
    }: {
      line: string;
      disposition: string;
    }) =>
      api<SalesInvoiceDetail>(
        `/sales-invoices/${invoice.id}/credit-disposition/`,
        { method: "POST", body: { line, disposition } },
      ),
    onSuccess: (inv) => {
      client.setQueryData(["sales-invoices", invoice.id], inv);
      client.invalidateQueries({ queryKey: ["sales-invoices"] });
      client.invalidateQueries({ queryKey: ["stock-levels"] });
    },
  });
  return (
    <>
      <ErrorNotice error={inspect.error} />
      <Table head={["Credit note", "Date", "Reason", "Lines", "Total", "By"]}>
        {invoice.credit_notes.map((n) => (
          <tr key={n.id}>
            <Td className="font-mono text-xs">{n.number}</Td>
            <Td>{n.date}</Td>
            <Td>{n.reason}</Td>
            <Td className="text-xs">
              {n.lines.map((l) => (
                <span key={l.id} className="block py-0.5">
                  {formatQuantity(l.quantity)} × {l.description}{" "}
                  {l.restocked
                    ? `(returned: ${l.disposition_label.toLowerCase()})`
                    : "(not returned)"}
                  {l.disposition === "pending" && canInspect ? (
                    <span className="ml-2 inline-flex gap-1">
                      <Button
                        variant="secondary"
                        disabled={inspect.isPending}
                        onClick={() =>
                          inspect.mutate({
                            line: l.id,
                            disposition: "restocked",
                          })
                        }
                      >
                        Restock
                      </Button>
                      <Button
                        variant="ghost"
                        disabled={inspect.isPending}
                        onClick={() =>
                          inspect.mutate({ line: l.id, disposition: "damaged" })
                        }
                      >
                        Damaged
                      </Button>
                    </span>
                  ) : null}
                </span>
              ))}
            </Td>
            <Td>{formatPrice(n.total)}</Td>
            <Td>{n.created_by_name}</Td>
          </tr>
        ))}
      </Table>
    </>
  );
}

function NewCreditNote({ invoice }: { invoice: SalesInvoiceDetail }) {
  const client = useQueryClient();
  const open = invoice.lines.filter(
    (l) => Number(l.quantity) > Number(l.credited_quantity),
  );
  const [quantities, setQuantities] = useState<Record<string, string>>({});
  const [restock, setRestock] = useState<Record<string, boolean>>({});
  const [reason, setReason] = useState("");
  const lines = creditNoteLines(open, quantities, restock);
  const valid =
    reason.trim() &&
    lines.length > 0 &&
    Object.values(quantities).every((q) => !q.trim() || isDecimal(q));
  const create = useMutation({
    mutationFn: () =>
      api<CreditNote>(`/sales-invoices/${invoice.id}/credit-note/`, {
        method: "POST",
        body: { reason: reason.trim(), lines },
      }),
    onSuccess: () => {
      setQuantities({});
      setReason("");
      client.invalidateQueries({ queryKey: ["sales-invoices", invoice.id] });
      client.invalidateQueries({ queryKey: ["sales-orders"] });
    },
  });
  return (
    <div className="mt-6">
      <Card title="Issue a credit note">
        <p className="mb-3 text-sm text-muted">
          The customer will owe less on this invoice. Goods that came back wait
          in quarantine, at the cost they left with, until someone with stock
          approval restocks them or marks them damaged; untick &ldquo;Goods
          returned&rdquo; for an allowance or goods the customer kept.
        </p>
        <Table head={["Item", "Can credit", "Credit now", "Goods returned"]}>
          {open.map((l) => (
            <tr key={l.id}>
              <Td>
                {l.description}
                <span className="block font-mono text-xs text-muted">
                  {l.sku}
                </span>
              </Td>
              <Td>
                {formatQuantity(
                  String(Number(l.quantity) - Number(l.credited_quantity)),
                )}{" "}
                {l.unit_code}
              </Td>
              <Td>
                <Input
                  aria-label={`Credit quantity for ${l.sku}`}
                  inputMode="decimal"
                  className="max-w-32"
                  value={quantities[l.id] ?? ""}
                  onChange={(e) =>
                    setQuantities((q) => ({ ...q, [l.id]: e.target.value }))
                  }
                />
              </Td>
              <Td>
                <input
                  type="checkbox"
                  aria-label={`Goods returned: ${l.sku}`}
                  checked={restock[l.id] ?? true}
                  onChange={(e) =>
                    setRestock((r) => ({ ...r, [l.id]: e.target.checked }))
                  }
                />
              </Td>
            </tr>
          ))}
        </Table>
        <div className="mt-4 flex flex-wrap items-end gap-2">
          <div className="min-w-64 flex-1">
            <Field label="Reason" htmlFor="credit-note-reason">
              <Input
                id="credit-note-reason"
                value={reason}
                onChange={(e) => setReason(e.target.value)}
              />
            </Field>
          </div>
          <Button
            disabled={!valid || create.isPending}
            onClick={() => create.mutate()}
          >
            Issue credit note
          </Button>
        </div>
        <div className="mt-2">
          <ErrorNotice error={create.error} />
        </div>
        {create.data ? (
          <p
            className="mt-2 text-sm"
            role="status"
            data-testid="credit-note-issued"
          >
            {create.data.number} issued for {formatPrice(create.data.total)},{" "}
            {formatDateTime(new Date().toISOString())}.
          </p>
        ) : null}
      </Card>
    </div>
  );
}
