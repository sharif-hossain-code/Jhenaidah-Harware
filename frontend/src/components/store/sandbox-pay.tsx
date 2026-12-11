"use client";

import { useQuery } from "@tanstack/react-query";
import { useParams } from "next/navigation";
import { useState } from "react";

import { ErrorNotice, Loading } from "@/components/ui";
import { api } from "@/lib/api";
import { formatPrice } from "@/lib/decimal";

type SandboxPayment = {
  reference: string;
  merchant: string;
  order_number: string;
  amount: string;
  currency: string;
  status: string;
  return_url: string;
};

/**
 * Stand-in for a payment gateway's hosted page, used only with the sandbox provider
 * (PAYMENT_SANDBOX_ENABLED). A real gateway hosts this page itself; no card details
 * are ever asked for or stored here.
 */
export function SandboxPay() {
  const { ref } = useParams<{ ref: string }>();
  const payment = useQuery({
    queryKey: ["sandbox-payment", ref],
    queryFn: () => api<SandboxPayment>(`/payments/sandbox/${ref}/`),
  });
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  async function finish(outcome: "succeed" | "fail") {
    setBusy(true);
    setError(null);
    try {
      const result = await api<{ return_url: string; result: string }>(`/payments/sandbox/${ref}/complete/`, {
        method: "POST",
        body: { outcome },
      });
      window.location.assign(result.return_url);
    } catch (err) {
      setError(err);
      setBusy(false);
    }
  }

  return (
    <main className="flex flex-1 items-center justify-center p-4">
      <div className="w-full max-w-sm space-y-4 rounded-xl bg-surface p-6 shadow-tag">
        <p className="rounded bg-gold/20 px-2 py-1 text-center text-xs font-semibold uppercase tracking-wide text-navy">
          Test payment · no money moves
        </p>
        {payment.isPending ? (
          <Loading />
        ) : payment.error ? (
          <ErrorNotice error={payment.error} />
        ) : (
          <>
            <div className="text-center">
              <p className="text-sm text-muted">{payment.data.merchant}</p>
              <h1 className="mt-1 text-lg font-semibold">Order {payment.data.order_number}</h1>
              <p className="mt-3 text-3xl font-bold text-navy" data-testid="sandbox-amount">
                {payment.data.currency} {formatPrice(payment.data.amount)}
              </p>
            </div>
            {payment.data.status === "pending" ? (
              <div className="space-y-2">
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => finish("succeed")}
                  className="w-full rounded-md bg-success px-4 py-2.5 font-semibold text-white hover:opacity-90 disabled:opacity-60"
                >
                  Pay (test)
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => finish("fail")}
                  className="w-full rounded-md border border-border px-4 py-2.5 font-medium hover:bg-background disabled:opacity-60"
                >
                  Decline
                </button>
              </div>
            ) : (
              <div className="space-y-2 text-center text-sm">
                <p>This payment is already {payment.data.status}.</p>
                <a href={payment.data.return_url} className="text-blue hover:underline">
                  Back to the store
                </a>
              </div>
            )}
            <ErrorNotice error={error} />
          </>
        )}
      </div>
    </main>
  );
}
