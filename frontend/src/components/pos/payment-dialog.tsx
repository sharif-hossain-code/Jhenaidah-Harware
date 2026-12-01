"use client";

import { useMutation } from "@tanstack/react-query";
import { useState } from "react";

import { Button, ErrorNotice, Field, Input } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { fromCents, isMoney, sumMoney, toCents } from "@/lib/money";
import { methodLabel, newIdempotencyKey, PAYMENT_METHODS, type PaymentMethod, type Quote, type RegisterSession, type Sale } from "@/lib/pos";

import { ManagerApproval } from "./approval";
import { Dialog } from "./dialog";

type Tender = { key: number; method: PaymentMethod; amount: string; tendered: string; reference: string };
let nextKey = 1;

/**
 * Take payment: one or more tenders that must add up to the total. Cash may be
 * over-tendered (change is shown). The backend checks the sum again, and the
 * idempotency key means a retried click can never charge or issue stock twice.
 */
export function PaymentDialog({
  session,
  quote,
  body,
  canDiscount,
  onClose,
  onDone,
}: {
  session: RegisterSession;
  quote: Quote;
  body: Record<string, unknown>;
  canDiscount: boolean;
  onClose: () => void;
  onDone: (sale: Sale) => void;
}) {
  const [key] = useState(newIdempotencyKey);
  const [tenders, setTenders] = useState<Tender[]>([]);
  const [method, setMethod] = useState<PaymentMethod>("cash");
  const [amount, setAmount] = useState(quote.total);
  const [reference, setReference] = useState("");
  const [asking, setAsking] = useState(false);
  const [token, setToken] = useState<string | null>(null);

  const total = toCents(quote.total);
  const applied = sumMoney(tenders.map((t) => t.amount));
  const remaining = total - applied;
  const change = sumMoney(tenders.map((t) => t.tendered)) - applied;

  function addTender() {
    if (!isMoney(amount) || toCents(amount) <= BigInt(0)) return;
    const value = toCents(amount);
    // Cash above what is due becomes change; other methods take at most what is due.
    const applies = value > remaining ? remaining : value;
    if (method !== "cash" && value > remaining) return;
    setTenders((ts) => [...ts, { key: nextKey++, method, amount: fromCents(applies), tendered: fromCents(value), reference: reference.trim() }]);
    setReference("");
    setAmount(fromCents(remaining - applies > BigInt(0) ? remaining - applies : BigInt(0)));
    setMethod("cash");
  }

  const pay = useMutation({
    mutationFn: (approval: string | null) =>
      api<Sale>("/sales/checkout/", {
        method: "POST",
        body: {
          ...body,
          idempotency_key: key,
          expected_total: quote.total,
          payments: tenders.map((t) => ({ method: t.method, amount: t.amount, tendered: t.tendered, reference: t.reference })),
          ...(approval ? { approval } : {}),
        },
      }),
    onSuccess: onDone,
    onError: (error) => {
      if (error instanceof ApiError && error.body.code === "price_override_denied") setAsking(true);
    },
  });

  function complete() {
    if (quote.needs_approval && !canDiscount && !token) setAsking(true);
    else pay.mutate(token);
  }

  const amountProblem = amount.trim() && !isMoney(amount) ? "Enter an amount with at most 2 decimals." : method !== "cash" && isMoney(amount) && toCents(amount) > remaining ? `${methodLabel(method)} cannot be more than the amount due.` : null;
  const needsReference = method !== "cash" && !reference.trim();

  return (
    <Dialog title="Payment" onClose={onClose} wide>
      <div className="space-y-4">
        <dl className="grid grid-cols-3 gap-3 text-center">
          <Stat label="Total" value={quote.total} testId="pay-total" />
          <Stat label="Paid" value={fromCents(applied)} />
          <Stat label={remaining > BigInt(0) ? "Still to pay" : "Change"} value={remaining > BigInt(0) ? fromCents(remaining) : fromCents(change)} testId={remaining > BigInt(0) ? "pay-remaining" : "pay-change"} strong />
        </dl>

        {tenders.length ? (
          <ul className="divide-y divide-border rounded-md border border-border text-sm" aria-label="Payments">
            {tenders.map((t) => (
              <li key={t.key} className="flex items-center justify-between gap-3 px-3 py-2">
                <span>
                  {methodLabel(t.method)}
                  {t.reference ? <span className="font-mono text-xs text-muted"> {t.reference}</span> : null}
                  {t.tendered !== t.amount ? <span className="text-muted"> (tendered {t.tendered})</span> : null}
                </span>
                <span className="flex items-center gap-2">
                  <span className="font-medium">{t.amount}</span>
                  <Button variant="ghost" aria-label={`Remove ${methodLabel(t.method)} ${t.amount}`} onClick={() => setTenders((ts) => ts.filter((x) => x.key !== t.key))}>
                    ✕
                  </Button>
                </span>
              </li>
            ))}
          </ul>
        ) : null}

        {remaining > BigInt(0) ? (
          <form
            className="space-y-3 rounded-md border border-dashed border-border p-3"
            onSubmit={(e) => {
              e.preventDefault();
              if (!amountProblem && !needsReference) addTender();
            }}
          >
            <div className="flex flex-wrap gap-2" role="group" aria-label="Payment method">
              {PAYMENT_METHODS.map(([m, label]) => (
                <Button key={m} type="button" variant={method === m ? "primary" : "secondary"} className="h-11 flex-1" aria-pressed={method === m} onClick={() => setMethod(m)}>
                  {label}
                </Button>
              ))}
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label={method === "cash" ? "Cash received" : "Amount"} htmlFor="pay-amount" error={amountProblem ?? undefined}>
                <Input id="pay-amount" inputMode="decimal" className="h-11 text-lg" value={amount} onChange={(e) => setAmount(e.target.value)} />
              </Field>
              {method !== "cash" ? (
                <Field label={method === "card" ? "Card approval code" : "Transfer reference"} htmlFor="pay-reference" hint="Never type the card number">
                  <Input id="pay-reference" className="h-11 font-mono" autoComplete="off" value={reference} onChange={(e) => setReference(e.target.value)} />
                </Field>
              ) : null}
            </div>
            <Button type="submit" variant="secondary" disabled={Boolean(amountProblem) || needsReference || !amount.trim()}>
              Add payment
            </Button>
          </form>
        ) : null}

        <ErrorNotice error={pay.error} />
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>
            Back to cart
          </Button>
          <Button className="h-12 px-6 text-base" disabled={remaining !== BigInt(0) || pay.isPending} onClick={complete}>
            {pay.isPending ? "Completing…" : "Complete sale"}
          </Button>
        </div>
      </div>
      {asking ? (
        <ManagerApproval
          permission="sales.discount"
          branch={session.branch}
          onClose={() => setAsking(false)}
          onApproved={(t) => {
            setAsking(false);
            setToken(t);
            pay.mutate(t);
          }}
        />
      ) : null}
    </Dialog>
  );
}

function Stat({ label, value, testId, strong = false }: { label: string; value: string; testId?: string; strong?: boolean }) {
  return (
    <div className="rounded-md bg-background p-3">
      <dt className="text-xs uppercase tracking-wide text-muted">{label}</dt>
      <dd className={strong ? "text-2xl font-bold text-navy" : "text-xl font-semibold"} data-testid={testId}>
        {value}
      </dd>
    </div>
  );
}
