"use client";

import { useMutation } from "@tanstack/react-query";
import { useState } from "react";

import { Button, ErrorNotice, Field, Input } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { groupDigits } from "@/lib/decimal";
import { cashSuggestions, fromCents, isMoney, sumMoney, toCents } from "@/lib/money";
import { creditRefusal } from "@/lib/orders";
import { methodLabel, needsReference as referenceNeeded, newIdempotencyKey, tillMethods, type PaymentMethod, type Quote, type RegisterSession, type Sale } from "@/lib/pos";

import { ManagerApproval } from "./approval";
import { Dialog } from "./dialog";
import { CloseIcon } from "./icons";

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
  canOverrideCredit = false,
  onClose,
  onDone,
}: {
  session: RegisterSession;
  quote: Quote;
  body: Record<string, unknown>;
  canDiscount: boolean;
  canOverrideCredit?: boolean;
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
  const [overrideReason, setOverrideReason] = useState("");
  const [askingCredit, setAskingCredit] = useState(false);
  const hasCustomer = Boolean(body.customer);

  const total = toCents(quote.total);
  const applied = sumMoney(tenders.map((t) => t.amount));
  const remaining = total - applied;
  const change = sumMoney(tenders.map((t) => t.tendered)) - applied;

  const amountProblem = amount.trim() && !isMoney(amount) ? "Enter an amount with at most 2 decimals." : method !== "cash" && isMoney(amount) && toCents(amount) > remaining ? `${methodLabel(method)} cannot be more than the amount due.` : null;
  const needsReference = referenceNeeded(method) && !reference.trim();
  const draftReady = !amountProblem && !needsReference && isMoney(amount) && toCents(amount) > BigInt(0);
  // The amount typed (or picked) already covers what is due: Complete sale takes it
  // as the last payment, so exact cash is one tap instead of "Add payment" first.
  const draftCovers = remaining > BigInt(0) && draftReady && toCents(amount) >= remaining;

  /** The typed amount as a payment: cash above what is due becomes change. */
  function draftTender(): Tender {
    const value = toCents(amount);
    const applies = value > remaining ? remaining : value;
    return { key: nextKey++, method, amount: fromCents(applies), tendered: fromCents(value), reference: reference.trim() };
  }

  function addTender() {
    if (!draftReady) return;
    const tender = draftTender();
    const left = remaining - toCents(tender.amount);
    setTenders((ts) => [...ts, tender]);
    setReference("");
    setAmount(fromCents(left > BigInt(0) ? left : BigInt(0)));
    setMethod("cash");
  }

  const pay = useMutation({
    mutationFn: ({ approval, credit, payments }: { approval: string | null; credit?: { reason: string; token: string | null }; payments: Tender[] }) =>
      api<Sale>("/sales/checkout/", {
        method: "POST",
        body: {
          ...body,
          idempotency_key: key,
          expected_total: quote.total,
          payments: payments.map((t) => ({ method: t.method, amount: t.amount, tendered: t.tendered, reference: t.reference })),
          ...(approval ? { approval } : {}),
          ...(credit ? { credit_override_reason: credit.reason, ...(credit.token ? { credit_approval: credit.token } : {}) } : {}),
        },
      }),
    onSuccess: onDone,
    onError: (error) => {
      if (error instanceof ApiError && error.body.code === "price_override_denied") setAsking(true);
    },
  });

  function complete() {
    let payments = tenders;
    if (remaining > BigInt(0)) {
      if (!draftCovers) return;
      payments = [...tenders, draftTender()];
      setTenders(payments);
      setReference("");
      setAmount("0.00");
    }
    if (quote.needs_approval && !canDiscount && !token) setAsking(true);
    else pay.mutate({ approval: token, payments });
  }
  const refused = creditRefusal(pay.error);
  const canComplete = (remaining === BigInt(0) || draftCovers) && !pay.isPending;

  return (
    <Dialog title="Payment" onClose={onClose} wide>
      <div className="space-y-4">
        <dl className="grid grid-cols-3 gap-3 text-center">
          <Stat label={`Total (${quote.currency})`} value={quote.total} testId="pay-total" />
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
                  <span className="font-medium tabular-nums">{groupDigits(t.amount)}</span>
                  <Button variant="ghost" className="h-11 w-11 px-0 text-muted hover:text-danger" aria-label={`Remove ${methodLabel(t.method)} ${t.amount}`} onClick={() => setTenders((ts) => ts.filter((x) => x.key !== t.key))}>
                    <CloseIcon />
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
              // Enter in the amount field: finish the sale when the amount covers it,
              // otherwise record this payment and take the next one.
              e.preventDefault();
              if (draftCovers) complete();
              else addTender();
            }}
          >
            <div className="flex flex-wrap gap-2" role="group" aria-label="Payment method">
              {tillMethods(hasCustomer).map(([m, label]) => (
                <Button key={m} type="button" variant={method === m ? "primary" : "secondary"} className="h-12 flex-1" aria-pressed={method === m}
                  onClick={() => {
                    setMethod(m);
                    // Card and transfer take the exact amount: drop cash over-tender when switching.
                    if (m !== "cash" && isMoney(amount) && toCents(amount) > remaining) setAmount(fromCents(remaining));
                  }}
                >
                  {label}
                </Button>
              ))}
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label={method === "cash" ? "Cash received" : "Amount"} htmlFor="pay-amount" error={amountProblem ?? undefined}>
                <Input id="pay-amount" data-autofocus inputMode="decimal" autoComplete="off" className="h-12 text-lg tabular-nums" value={amount} onChange={(e) => setAmount(e.target.value)} onFocus={(e) => e.currentTarget.select()} />
              </Field>
              {referenceNeeded(method) ? (
                <Field label={method === "card" ? "Card approval code" : "Transfer reference"} htmlFor="pay-reference" hint="Never type the card number">
                  <Input id="pay-reference" className="h-12 font-mono" autoComplete="off" value={reference} onChange={(e) => setReference(e.target.value)} />
                </Field>
              ) : null}
            </div>
            {method === "cash" ? (
              <div className="flex flex-wrap gap-2" role="group" aria-label="Cash received, quick amounts">
                {cashSuggestions(remaining).map((value, i) => (
                  <Button
                    key={value}
                    type="button"
                    variant={amount === value ? "primary" : "secondary"}
                    className="h-12 min-w-24 flex-1 tabular-nums"
                    aria-pressed={amount === value}
                    onClick={() => setAmount(value)}
                  >
                    {i === 0 ? `Exact ${groupDigits(value)}` : groupDigits(value)}
                  </Button>
                ))}
              </div>
            ) : null}
            <Button type="button" variant="secondary" className="h-11" disabled={!draftReady} onClick={addTender}>
              Add payment
            </Button>
            {draftCovers ? (
              <p className="text-sm text-muted">
                {methodLabel(method)} {groupDigits(fromCents(toCents(amount)))}
                {toCents(amount) > remaining ? `, change ${groupDigits(fromCents(toCents(amount) - remaining))}` : ""}. Complete sale takes it now, or add another payment to split.
              </p>
            ) : null}
          </form>
        ) : null}

        {refused ? (
          <div className="space-y-2 rounded-md border border-danger/40 p-3 text-sm" role="alert">
            <p className="font-medium">{refused.code === "credit_hold" ? "This customer is on credit hold." : "This is more than the customer's available credit."}</p>
            <p>{refused.message}</p>
            <Field label="Reason to go over credit" htmlFor="pay-credit-reason" hint="Recorded with the approver's name">
              <Input id="pay-credit-reason" value={overrideReason} onChange={(e) => setOverrideReason(e.target.value)} />
            </Field>
            <Button
              variant="secondary"
              disabled={!overrideReason.trim() || pay.isPending}
              onClick={() => (canOverrideCredit ? pay.mutate({ approval: token, credit: { reason: overrideReason.trim(), token: null }, payments: tenders }) : setAskingCredit(true))}
            >
              {canOverrideCredit ? "Complete with override" : "Ask a manager to approve"}
            </Button>
          </div>
        ) : (
          <ErrorNotice error={pay.error} />
        )}
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>
            Back to cart
          </Button>
          <Button className="h-12 px-6 text-base" disabled={!canComplete} onClick={complete}>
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
            pay.mutate({ approval: t, payments: tenders });
          }}
        />
      ) : null}
      {askingCredit ? (
        <ManagerApproval
          permission="customers.credit_override"
          branch={session.branch}
          onClose={() => setAskingCredit(false)}
          onApproved={(t) => {
            setAskingCredit(false);
            pay.mutate({ approval: token, credit: { reason: overrideReason.trim(), token: t }, payments: tenders });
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
      <dd className={`tabular-nums ${strong ? "text-2xl font-bold text-navy" : "text-xl font-semibold"}`} data-testid={testId}>
        {groupDigits(value)}
      </dd>
    </div>
  );
}
