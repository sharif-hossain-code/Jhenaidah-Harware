"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState } from "react";

import { api, ApiError } from "@/lib/api";
import { formatStoreDate, formatStoreDay, localName, translator, type Lang } from "@/lib/i18n";
import { formatMoney, formatQuantity, shopErrorMessage, useShopConfig, type CustomerDelivery, type CustomerOrder } from "@/lib/shop";

import { loadLine } from "@/lib/yard";

import { StoreNotice } from "./shell";

function Pill({ tone, children }: { tone: "info" | "success" | "danger" | "neutral"; children: string }) {
  const styles = {
    info: "bg-blue/10 text-navy",
    success: "bg-success/10 text-success",
    danger: "bg-danger/10 text-danger",
    neutral: "bg-background text-muted",
  }[tone];
  return <span className={`inline-block rounded-full px-2 py-0.5 text-xs font-medium ${styles}`}>{children}</span>;
}

/** Order, payment and fulfilment state, each shown on its own. */
export function OrderBadges({
  lang,
  order,
}: {
  lang: Lang;
  order: Pick<CustomerOrder, "status" | "payment_status" | "fulfilment_status"> & Partial<Pick<CustomerOrder, "fulfilment_method">>;
}) {
  const t = translator(lang);
  const statusTone = order.status === "confirmed" || order.status === "completed" ? "success" : order.status === "pending_payment" ? "info" : "danger";
  const payTone = order.payment_status === "paid" ? "success" : order.payment_status === "unpaid" ? "neutral" : "info";
  return (
    <span className="flex flex-wrap gap-1.5">
      <Pill tone={statusTone}>{t(`status.${order.status}`)}</Pill>
      <Pill tone={payTone}>{t(`payment.${order.payment_status}`)}</Pill>
      {order.fulfilment_status !== "not_required" ? (
        <Pill tone={order.fulfilment_status === "unfulfilled" ? "neutral" : "success"}>{order.fulfilment_status === "fulfilled" && order.fulfilment_method === "delivery" ? t("fulfilment.delivered") : t(`fulfilment.${order.fulfilment_status}`)}</Pill>
      ) : null}
    </span>
  );
}

/** Each delivery of the order: when, who is bringing it, and who received it. */
function DeliveryTimeline({ lang, deliveries, partial }: { lang: Lang; deliveries: CustomerDelivery[]; partial: boolean }) {
  const t = translator(lang);
  if (deliveries.length === 0 && !partial) return null;
  const tone = (d: CustomerDelivery) => (d.status === "delivered" ? "success" : d.status === "failed" ? "danger" : "info");
  return (
    <section aria-labelledby="deliveries" className="rounded-lg bg-surface p-4 text-sm shadow-tag" data-testid="order-deliveries">
      <h2 id="deliveries" className="mb-2 font-semibold">
        {t("delivery.title")}
      </h2>
      {partial ? <p className="mb-2 text-muted">{t("delivery.partial")}</p> : null}
      <ol className="space-y-3">
        {deliveries.map((d) => (
          <li key={d.number} className="space-y-1">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span dir="ltr" className="font-mono text-xs">
                {d.number}
              </span>
              <Pill tone={tone(d)}>{t(`delivery.status.${d.status}`)}</Pill>
            </div>
            {d.scheduled_date && d.status !== "delivered" ? (
              <p>{t("delivery.when", { date: formatStoreDay(lang, d.scheduled_date), slot: d.slot ? t(`delivery.slot.${d.slot}`) : "" })}</p>
            ) : null}
            {d.driver_name ? (
              <p>
                {t("delivery.driver", { name: d.driver_name })} ·{" "}
                <a dir="ltr" className="text-blue hover:underline" href={`tel:${(d.driver_phone ?? "").replace(/\s/g, "")}`}>
                  {d.driver_phone}
                </a>
              </p>
            ) : null}
            {d.status === "delivered" && d.recipient_name ? (
              <p>{t("delivery.receivedBy", { name: d.recipient_name, date: formatStoreDate(lang, d.delivered_at) })}</p>
            ) : null}
            {d.status === "failed" ? (
              <p className="text-danger">{t("delivery.failed", { reason: t(`delivery.reason.${(d.failure_reason ?? "other") as "other"}`) })}</p>
            ) : null}
          </li>
        ))}
      </ol>
    </section>
  );
}

/**
 * The order as one continuous load line from yard to site: a solid rule where it has
 * travelled, a dashed one where it has yet to go, and the line cut short if the
 * order did not go ahead.
 */
function LoadLine({ lang, order }: { lang: Lang; order: CustomerOrder }) {
  const t = translator(lang);
  const { stops, stopped } = loadLine(order);
  return (
    <section aria-labelledby="load" className="tag-stock px-5 py-5" data-testid="order-load-line">
      <h2 id="load" className="mb-5 text-sm font-bold text-navy">
        {t("load.title")}
      </h2>
      <ol className="grid gap-y-4 sm:grid-flow-col sm:auto-cols-fr">
        {stops.map((s, i) => {
          const last = i === stops.length - 1;
          const travelled = s.state === "done" && stops[i + 1]?.state === "done";
          return (
            <li key={s.key} className="relative flex items-center gap-3 sm:flex-col sm:items-start" aria-current={s.state === "current" ? "step" : undefined}>
              {!last ? (
                <span
                  aria-hidden
                  className={`absolute start-[0.6875rem] top-6 h-[calc(100%+0.25rem)] w-0 border-s-[3px] sm:start-6 sm:top-[0.6875rem] sm:h-0 sm:w-[calc(100%-1rem)] sm:border-s-0 sm:border-t-[3px] ${
                    travelled ? "border-plate" : "border-dashed border-rule"
                  }`}
                />
              ) : null}
              <span
                aria-hidden
                className={`relative z-10 flex h-6 w-6 shrink-0 items-center justify-center ${
                  s.state === "done" ? "bg-plate" : s.state === "current" ? "bg-gold ring-4 ring-gold/30" : s.state === "problem" ? "bg-danger ring-4 ring-danger/20" : "border-[3px] border-rule bg-surface"
                }`}
              >
                {s.state === "done" ? (
                  <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="white" strokeWidth={3} strokeLinecap="round" strokeLinejoin="round">
                    <path d="M5 12l5 5 9-10" />
                  </svg>
                ) : null}
              </span>
              <span className={`text-sm sm:pe-2 ${s.state === "todo" ? "text-muted" : "font-semibold text-foreground"}`}>
                {t(`load.${s.key}`)}
                {s.state === "problem" ? <span className="block text-xs font-medium text-danger">{t("load.problem")}</span> : null}
                {s.state === "done" || s.state === "current" ? <span className="sr-only"> ({t(s.state === "done" ? "load.done" : "load.now")})</span> : null}
              </span>
            </li>
          );
        })}
      </ol>
      {stopped ? <p className="mt-4 text-sm font-medium text-danger">{t("load.stopped")}</p> : null}
    </section>
  );
}

export function OrderView({ lang, number }: { lang: Lang; number: string }) {
  const t = translator(lang);
  const search = useSearchParams();
  const key = search.get("key") ?? undefined;
  const client = useQueryClient();
  const config = useShopConfig();
  const [message, setMessage] = useState<string | null>(search.get("payment") === "error" ? t("checkout.paymentError", { number }) : null);
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const order = useQuery({
    queryKey: ["shop", "orders", number, key ?? ""],
    queryFn: () => api<CustomerOrder>(`/shop/orders/${encodeURIComponent(number)}/`, { params: { key } }),
    // While a payment is in flight the webhook may land any moment.
    refetchInterval: (q) => (q.state.data?.payments.some((p) => p.status === "pending") && q.state.data.status === "pending_payment" ? 5000 : false),
  });

  if (order.isPending) return <p className="text-sm text-muted">{t("common.loading")}</p>;
  if (order.error) {
    return (
      <div className="space-y-3">
        <StoreNotice tone="danger">{order.error instanceof ApiError && order.error.status === 404 ? t("order.notFound") : shopErrorMessage(t, order.error)}</StoreNotice>
        <Link href={`/${lang}/track`} className="text-blue hover:underline">
          {t("nav.track")}
        </Link>
      </div>
    );
  }
  const o = order.data;
  const latestPayment = o.payments[0];
  const params = key ? { key } : undefined;

  async function pay() {
    setBusy(true);
    setMessage(null);
    try {
      const { checkout_url } = await api<{ checkout_url: string }>(`/shop/orders/${o.number}/pay/`, { method: "POST", params });
      window.location.assign(checkout_url);
    } catch (err) {
      setMessage(shopErrorMessage(t, err));
      setBusy(false);
    }
  }

  async function cancel() {
    setBusy(true);
    setMessage(null);
    try {
      const updated = await api<CustomerOrder>(`/shop/orders/${o.number}/cancel/`, { method: "POST", params });
      client.setQueryData(["shop", "orders", number, key ?? ""], updated);
      setConfirming(false);
    } catch (err) {
      setMessage(shopErrorMessage(t, err));
    } finally {
      setBusy(false);
    }
  }

  const address = Object.values(o.delivery_address ?? {}).filter(Boolean).join(", ");
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-navy">
            {t("order.title", { number: "" })}
            <span dir="ltr" data-testid="order-number" className="font-mono">
              {o.number}
            </span>
          </h1>
          <p className="text-sm text-muted">{t("order.placed", { date: formatStoreDate(lang, o.created_at) })}</p>
        </div>
        <div data-testid="order-status">
          <OrderBadges lang={lang} order={o} />
        </div>
      </div>

      <LoadLine lang={lang} order={o} />

      {o.status === "confirmed" && o.payment_status === "paid" && search.get("key") ? (
        <StoreNotice tone="success">{t("order.thanks")}</StoreNotice>
      ) : null}
      {o.status === "pending_payment" && latestPayment?.status === "failed" ? <StoreNotice tone="danger">{t("order.paymentFailed")}</StoreNotice> : null}
      {o.status === "pending_payment" && o.expires_at ? (
        <StoreNotice>{t("order.payBy", { time: formatStoreDate(lang, o.expires_at) })}</StoreNotice>
      ) : null}
      {message ? <StoreNotice tone="danger">{message}</StoreNotice> : null}

      {o.can_pay || o.can_cancel ? (
        <div className="flex flex-wrap gap-2">
          {o.can_pay ? (
            <button type="button" disabled={busy} onClick={pay} className="rounded-md bg-blue px-4 py-2 font-semibold text-white hover:bg-navy disabled:opacity-60">
              {t("order.payNow")}
            </button>
          ) : null}
          {o.can_cancel && !confirming ? (
            <button type="button" disabled={busy} onClick={() => setConfirming(true)} className="rounded-md border border-border bg-surface px-4 py-2 text-sm">
              {t("order.cancel")}
            </button>
          ) : null}
        </div>
      ) : null}
      {confirming ? (
        <div role="alertdialog" aria-labelledby="cancel-q" className="space-y-3 rounded-lg border border-danger/40 bg-surface p-4">
          <p id="cancel-q">{t("order.cancelConfirm")}</p>
          <div className="flex gap-2">
            <button type="button" disabled={busy} onClick={cancel} className="rounded-md bg-danger px-4 py-2 text-sm font-semibold text-white">
              {t("order.cancel")}
            </button>
            <button type="button" onClick={() => setConfirming(false)} className="rounded-md border border-border px-4 py-2 text-sm">
              {t("order.keepOrder")}
            </button>
          </div>
        </div>
      ) : null}

      <div className="grid grid-cols-[minmax(0,1fr)] gap-4 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <section aria-labelledby="items" className="rounded-lg bg-surface p-4 shadow-tag">
          <h2 id="items" className="mb-3 font-semibold">
            {t("order.items")}
          </h2>
          <ul className="divide-y divide-border text-sm">
            {o.lines.map((l) => (
              <li key={l.line_no} className="flex justify-between gap-3 py-2">
                <span className="min-w-0">
                  <Link href={`/${lang}/p/${l.slug}`} className="font-medium hover:text-blue">
                    {localName(lang, l)}
                  </Link>
                  <span className="block text-xs text-muted">
                    {formatQuantity(l.quantity)} {lang === "ar" && l.unit_name_ar ? l.unit_name_ar : l.unit_code} × {formatMoney(lang, l.unit_price, o.currency)}
                  </span>
                </span>
                <span className="shrink-0 font-medium">{formatMoney(lang, l.line_total, o.currency)}</span>
              </li>
            ))}
          </ul>
          <dl className="mt-2 space-y-1 border-t border-border pt-2 text-sm">
            <div className="flex justify-between">
              <dt>{t("cart.subtotal")}</dt>
              <dd>{formatMoney(lang, o.subtotal, o.currency)}</dd>
            </div>
            {o.fulfilment_method === "delivery" ? (
              <div className="flex justify-between">
                <dt>{t("checkout.delivery_fee")}</dt>
                <dd>{Number(o.delivery_fee) === 0 ? t("checkout.free") : formatMoney(lang, o.delivery_fee, o.currency)}</dd>
              </div>
            ) : null}
            <div className="flex justify-between font-bold">
              <dt>{t("cart.total")}</dt>
              <dd data-testid="order-total">{formatMoney(lang, o.total, o.currency)}</dd>
            </div>
          </dl>
        </section>
        <aside className="space-y-4">
          <section className="rounded-lg bg-surface p-4 text-sm shadow-tag">
            <h2 className="mb-2 font-semibold">{o.fulfilment_method === "pickup" ? t("checkout.pickup") : t("checkout.delivery")}</h2>
            {o.fulfilment_method === "pickup" ? (
              <p>
                {t("order.pickupAt", { place: localName(lang, o.warehouse) })}
                {o.warehouse.address ? <span className="block text-muted">{o.warehouse.address}</span> : null}
              </p>
            ) : (
              <p>
                {t("order.deliverTo")}: <bdi>{address || "—"}</bdi>
                {o.delivery_zone ? <span className="block text-muted">{localName(lang, o.delivery_zone)}</span> : null}
              </p>
            )}
            <p className="mt-2 text-muted">
              {o.contact_name} · <span dir="ltr">{o.contact_phone}</span>
            </p>
          </section>
          {o.fulfilment_method === "delivery" ? (
            <DeliveryTimeline lang={lang} deliveries={o.deliveries ?? []} partial={o.fulfilment_status === "partially_fulfilled"} />
          ) : null}
          {o.payments.length > 0 ? (
            <section className="rounded-lg bg-surface p-4 text-sm shadow-tag">
              <h2 className="mb-2 font-semibold">{t("order.payments")}</h2>
              <ul className="space-y-1">
                {o.payments.map((p) => (
                  <li key={p.created_at} className="flex justify-between gap-2">
                    <span>{t(`paymentRow.${p.status}`)}</span>
                    <span>{formatMoney(lang, p.amount, o.currency)}</span>
                  </li>
                ))}
              </ul>
            </section>
          ) : null}
          {o.refunds.length > 0 ? (
            <section className="rounded-lg bg-surface p-4 text-sm shadow-tag" data-testid="order-refunds">
              <h2 className="mb-2 font-semibold">{t("order.refunds")}</h2>
              <ul className="space-y-1">
                {o.refunds.map((r) => (
                  <li key={r.created_at} className="flex justify-between gap-2">
                    <span>{t(`refundRow.${r.status}`)}</span>
                    <span>{formatMoney(lang, r.amount, o.currency)}</span>
                  </li>
                ))}
              </ul>
            </section>
          ) : null}
          {config.data?.contact_phone ? (
            <p className="text-sm text-muted">
              {t("order.contactStore")}
              <span dir="ltr">{config.data.contact_phone}</span>
            </p>
          ) : null}
        </aside>
      </div>
    </div>
  );
}
