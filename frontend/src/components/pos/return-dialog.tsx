"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import { Button, ErrorNotice, Field, Input, Select } from "@/components/ui";
import { api, ApiError, type Paginated } from "@/lib/api";
import { splitSerialText } from "@/lib/cart";
import { formatQuantity, isDecimal } from "@/lib/decimal";
import { canInBranch } from "@/lib/permissions";
import { needsReference, newIdempotencyKey, PAYMENT_METHODS, type PaymentMethod, type RegisterSession, type Sale, type SaleListRow, type SaleReturn } from "@/lib/pos";
import { useMe } from "@/lib/session";

import { ManagerApproval } from "./approval";
import { Dialog } from "./dialog";

/**
 * Take goods back against a receipt. They go into quarantine (not sellable) until a
 * manager inspects them; the refund can never exceed what is left on the sale.
 */
export function ReturnDialog({ session, onClose }: { session: RegisterSession; onClose: () => void }) {
  const { data: me } = useMe();
  const [number, setNumber] = useState("");
  const [saleId, setSaleId] = useState<string | null>(null);
  const [qty, setQty] = useState<Record<string, string>>({});
  const [serials, setSerials] = useState<Record<string, string>>({});
  const [reason, setReason] = useState("");
  const [method, setMethod] = useState<PaymentMethod>("cash");
  const [reference, setReference] = useState("");
  const [key] = useState(newIdempotencyKey);
  const [asking, setAsking] = useState(false);
  const [done, setDone] = useState<SaleReturn | null>(null);

  const find = useMutation({
    mutationFn: async () => {
      const found = await api<Paginated<SaleListRow>>("/sales/", { params: { search: number.trim(), status: "completed", branch: session.branch } });
      const exact = found.results.find((s) => s.number.toUpperCase() === number.trim().toUpperCase()) ?? (found.results.length === 1 ? found.results[0] : null);
      if (!exact) throw new Error("No completed sale with that number in this branch.");
      return exact.id;
    },
    onSuccess: setSaleId,
  });
  const sale = useQuery({ queryKey: ["sales", saleId], queryFn: () => api<Sale>(`/sales/${saleId}/`), enabled: Boolean(saleId) });

  const chosen = (sale.data?.lines ?? []).filter((l) => (qty[l.id] ?? "").trim());
  const qtyValid = chosen.length > 0 && chosen.every((l) => isDecimal(qty[l.id]) && Number(qty[l.id]) > 0);
  const submit = useMutation({
    mutationFn: (approval: string | null) =>
      api<SaleReturn>("/sale-returns/", {
        method: "POST",
        body: {
          session: session.id,
          sale: saleId,
          idempotency_key: key,
          reason: reason.trim(),
          refund_method: method,
          refund_reference: reference.trim(),
          lines: chosen.map((l) => ({ sale_line: l.id, quantity: qty[l.id].trim(), ...(l.tracking === "serial" ? { serials: splitSerialText(serials[l.id] ?? "") } : {}) })),
          ...(approval ? { approval } : {}),
        },
      }),
    onSuccess: setDone,
    onError: (e) => {
      if (e instanceof ApiError && e.body.code === "approval_required") setAsking(true);
    },
  });
  const allowed = canInBranch(me, "sales.refund", session.branch);

  return (
    <Dialog title="Return and refund" onClose={onClose} wide>
      {done ? (
        <div className="space-y-3 text-center" role="status">
          <p className="text-sm text-muted">Refund recorded</p>
          <p className="text-2xl font-bold text-navy">{done.number}</p>
          <p>
            Refund {done.refund_total} by {done.refund_method_label}. The goods are waiting for inspection.
          </p>
          <div className="flex justify-center gap-2">
            <Link href={`/pos/return-receipts/${done.id}`} className="inline-flex h-12 items-center rounded-md bg-blue px-5 text-base font-medium text-white hover:bg-navy">
              Print refund receipt
            </Link>
            <Button variant="secondary" onClick={onClose}>
              Done
            </Button>
          </div>
        </div>
      ) : !saleId ? (
        <form
          className="flex flex-wrap items-end gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            find.mutate();
          }}
        >
          <div className="min-w-0 flex-1">
            <Field label="Receipt number" htmlFor="return-number">
              <Input id="return-number" className="h-11 font-mono" placeholder="INV-…" value={number} onChange={(e) => setNumber(e.target.value)} />
            </Field>
          </div>
          <Button type="submit" className="h-11" disabled={!number.trim() || find.isPending}>
            Find sale
          </Button>
          <div className="basis-full">
            <ErrorNotice error={find.error} />
          </div>
        </form>
      ) : sale.data ? (
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault();
            if (allowed) submit.mutate(null);
            else setAsking(true);
          }}
        >
          <p className="text-sm">
            Sale <span className="font-mono">{sale.data.number}</span> · {sale.data.customer_name || "Walk-in"} · total {sale.data.total} · refundable{" "}
            <span className="font-semibold">{sale.data.refundable}</span>
          </p>
          <ul className="divide-y divide-border" aria-label="Sold items">
            {sale.data.lines.map((l) => {
              const left = Number(l.quantity) - Number(l.returned_quantity);
              return (
                <li key={l.id} className="grid gap-2 py-2 sm:grid-cols-[minmax(0,1fr)_120px]">
                  <div>
                    <p className="font-medium">{l.item_name}</p>
                    <p className="text-xs text-muted">
                      Sold {formatQuantity(l.quantity)} {l.unit_code} at {l.unit_price} · returned {formatQuantity(l.returned_quantity)}
                    </p>
                  </div>
                  <div>
                    <label className="sr-only" htmlFor={`ret-${l.id}`}>
                      Return quantity for {l.sku}
                    </label>
                    <Input id={`ret-${l.id}`} inputMode="decimal" placeholder="0" disabled={left <= 0} value={qty[l.id] ?? ""} onChange={(e) => setQty({ ...qty, [l.id]: e.target.value })} />
                  </div>
                  {l.tracking === "serial" && (qty[l.id] ?? "").trim() ? (
                    <div className="sm:col-span-2">
                      <Field label={`Returned serials for ${l.sku}`} htmlFor={`ret-sn-${l.id}`} hint={`Sold: ${l.serials.join(", ")}`}>
                        <Input id={`ret-sn-${l.id}`} className="font-mono" value={serials[l.id] ?? ""} onChange={(e) => setSerials({ ...serials, [l.id]: e.target.value })} />
                      </Field>
                    </div>
                  ) : null}
                </li>
              );
            })}
          </ul>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Reason" htmlFor="return-reason">
              <Input id="return-reason" value={reason} onChange={(e) => setReason(e.target.value)} />
            </Field>
            <Field label="Refund by" htmlFor="return-method">
              <Select id="return-method" value={method} onChange={(e) => setMethod(e.target.value as PaymentMethod)}>
                {PAYMENT_METHODS.filter(([m]) => m !== "on_account" || sale.data?.payments.some((p) => p.method === "on_account")).map(([m, label]) => (
                  <option key={m} value={m}>
                    {label}
                  </option>
                ))}
              </Select>
            </Field>
            {needsReference(method) ? (
              <Field label="Refund reference" htmlFor="return-reference">
                <Input id="return-reference" className="font-mono" value={reference} onChange={(e) => setReference(e.target.value)} />
              </Field>
            ) : null}
          </div>
          <ErrorNotice error={submit.error instanceof ApiError && submit.error.body.code === "approval_required" ? null : submit.error} />
          <div className="flex justify-end gap-2">
            <Button type="button" variant="secondary" onClick={() => setSaleId(null)}>
              Another sale
            </Button>
            <Button type="submit" disabled={!qtyValid || !reason.trim() || (needsReference(method) && !reference.trim()) || submit.isPending}>
              Refund
            </Button>
          </div>
        </form>
      ) : (
        <ErrorNotice error={sale.error} />
      )}
      {asking ? (
        <ManagerApproval
          permission="sales.refund"
          branch={session.branch}
          onClose={() => setAsking(false)}
          onApproved={(t) => {
            setAsking(false);
            submit.mutate(t);
          }}
        />
      ) : null}
    </Dialog>
  );
}
