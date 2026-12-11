"use client";

import { useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useRef, useState, type FormEvent, type ReactNode } from "react";

import { api, ApiError } from "@/lib/api";
import { localName, translator, type Lang } from "@/lib/i18n";
import {
  CART_KEY,
  formatMoney,
  formatQuantity,
  shopErrorMessage,
  unitName,
  useCart,
  useShopAccount,
  useShopConfig,
  type CheckoutResult,
  type ShopAccount,
  type ShopConfig,
} from "@/lib/shop";

import { StoreNotice } from "./shell";

function newKey(): string {
  return typeof crypto !== "undefined" && "randomUUID" in crypto
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

function TextField({
  id,
  label,
  error,
  children,
}: {
  id: string;
  label: string;
  error?: string;
  children: ReactNode;
}) {
  return (
    <div className="space-y-1">
      <label htmlFor={id} className="block text-sm font-medium">
        {label}
      </label>
      {children}
      {error ? (
        <p id={`${id}-error`} className="text-sm text-danger" role="alert">
          {error}
        </p>
      ) : null}
    </div>
  );
}

const input = "w-full rounded-md border border-border bg-surface px-3 py-2 text-sm aria-[invalid=true]:border-danger";

export function Checkout({ lang }: { lang: Lang }) {
  const t = translator(lang);
  const config = useShopConfig();
  const account = useShopAccount();
  if (config.isPending || account.isPending) return <p className="text-sm text-muted">{t("common.loading")}</p>;
  if (config.error) return <StoreNotice tone="danger">{shopErrorMessage(t, config.error)}</StoreNotice>;
  if (!config.data.is_open) return <StoreNotice tone="danger">{t("error.store_closed")}</StoreNotice>;
  const signedIn = account.data ?? null;
  if (!signedIn && !config.data.allow_guest_checkout) {
    return (
      <div className="space-y-3">
        <h1 className="text-2xl font-bold text-navy">{t("checkout.title")}</h1>
        <StoreNotice>{t("checkout.signInRequired")}</StoreNotice>
        <Link href={`/${lang}/account?next=checkout`} className="inline-block rounded-md bg-blue px-4 py-2 font-medium text-white">
          {t("account.signIn")}
        </Link>
      </div>
    );
  }
  // Keyed by the account so the form starts with that account's details.
  return <CheckoutForm key={signedIn?.id ?? "guest"} lang={lang} config={config.data} account={signedIn} />;
}

function CheckoutForm({ lang, config, account }: { lang: Lang; config: ShopConfig; account: ShopAccount | null }) {
  const t = translator(lang);
  const router = useRouter();
  const client = useQueryClient();
  const [method, setMethod] = useState<"delivery" | "pickup">(config.delivery ? "delivery" : "pickup");
  const [pickup, setPickup] = useState(config.pickup_points[0]?.id ?? "");
  const zones = config.delivery_zones ?? [];
  const [zone, setZone] = useState(zones[0]?.id ?? "");
  const chosenZone = zones.find((z) => z.id === zone);
  const [form, setForm] = useState({
    contact_name: account?.name ?? "",
    contact_email: account?.email ?? "",
    contact_phone: account?.phone ?? "",
    area: "",
    street: "",
    building: "",
    details: "",
    note: "",
  });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [message, setMessage] = useState<string | null>(null);
  const [placing, setPlacing] = useState(false);
  // One key per attempt: a retry after a lost response cannot place a second order.
  const key = useRef(newKey());
  const quote = useCart(method === "pickup" ? { method, warehouse: pickup || undefined } : { method, zone: zone || undefined });
  const set = (name: keyof typeof form) => (e: { target: { value: string } }) => {
    setForm((f) => ({ ...f, [name]: e.target.value }));
    key.current = newKey();
  };
  const q = quote.data;
  // While the summary shows the previous quote, the order waits for the real one.
  const quoting = quote.isPlaceholderData;
  const canPlace = q && !quoting && q.lines.length > 0 && q.problems.length === 0 && q.total !== null && !placing;

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!q || q.total === null) return;
    setPlacing(true);
    setErrors({});
    setMessage(null);
    try {
      const result = await api<CheckoutResult>("/shop/checkout/", {
        method: "POST",
        body: {
          idempotency_key: key.current,
          fulfilment_method: method,
          pickup_warehouse: method === "pickup" ? pickup : null,
          delivery_zone: method === "delivery" && zone ? zone : null,
          contact_name: form.contact_name,
          contact_email: form.contact_email,
          contact_phone: form.contact_phone,
          delivery_address:
            method === "delivery" ? { area: form.area, street: form.street, building: form.building, details: form.details } : undefined,
          note: form.note,
          language: lang,
          expected_total: q.total,
        },
      });
      await client.invalidateQueries({ queryKey: CART_KEY });
      const orderPath = `/${lang}/orders/${result.order.number}?key=${result.order.key}`;
      if (result.checkout_url) {
        window.location.assign(result.checkout_url);
        return;
      }
      router.push(`${orderPath}${result.payment_error ? "&payment=error" : ""}`);
    } catch (err) {
      if (err instanceof ApiError && err.status === 400) {
        setErrors(err.fieldErrors());
        setMessage(err.fieldErrors().non_field_errors ?? shopErrorMessage(t, err));
      } else {
        if (err instanceof ApiError && (err.body.code === "price_changed" || err.body.code === "cart_problem")) {
          await quote.refetch();
          key.current = newKey();
        }
        setMessage(shopErrorMessage(t, err));
      }
      setPlacing(false);
    }
  }

  const deliveryHint = zones.length > 0
    ? t("checkout.deliveryHintZones")
    : config.free_delivery_over
    ? t("checkout.deliveryHint", {
        fee: formatMoney(lang, config.delivery_fee, config.currency),
        over: formatMoney(lang, config.free_delivery_over, config.currency),
      })
    : t("checkout.deliveryHintFlat", { fee: formatMoney(lang, config.delivery_fee, config.currency) });

  return (
    <form onSubmit={submit} noValidate className="space-y-4">
      <h1 className="text-2xl font-bold text-navy">{t("checkout.title")}</h1>
      {!account ? (
        <p className="text-sm">
          {t("checkout.guestOrSignIn")}{" "}
          <Link href={`/${lang}/account?next=checkout`} className="font-medium text-blue hover:underline">
            {t("account.signIn")}
          </Link>
        </p>
      ) : null}
      <div className="grid grid-cols-[minmax(0,1fr)] gap-4 lg:grid-cols-[minmax(0,1fr)_22rem]">
        <div className="space-y-4">
          <fieldset className="space-y-2 rounded-lg bg-surface p-4 shadow-tag">
            <legend className="px-1 font-semibold">{t("checkout.how")}</legend>
            {config.delivery ? (
              <label className="flex cursor-pointer gap-3 rounded-md border border-border p-3 has-[:checked]:border-blue has-[:checked]:bg-blue/5">
                <input
                  type="radio"
                  name="method"
                  value="delivery"
                  checked={method === "delivery"}
                  onChange={() => {
                    setMethod("delivery");
                    key.current = newKey();
                  }}
                />
                <span>
                  <span className="block font-medium">{t("checkout.delivery")}</span>
                  <span className="block text-xs text-muted">{deliveryHint}</span>
                </span>
              </label>
            ) : null}
            {config.pickup_points.length > 0 ? (
              <label className="flex cursor-pointer gap-3 rounded-md border border-border p-3 has-[:checked]:border-blue has-[:checked]:bg-blue/5">
                <input
                  type="radio"
                  name="method"
                  value="pickup"
                  checked={method === "pickup"}
                  onChange={() => {
                    setMethod("pickup");
                    key.current = newKey();
                  }}
                />
                <span>
                  <span className="block font-medium">{t("checkout.pickup")}</span>
                  <span className="block text-xs text-muted">{t("checkout.pickupHint")}</span>
                </span>
              </label>
            ) : null}
            {method === "pickup" ? (
              <TextField id="pickup" label={t("checkout.pickupPoint")} error={errors.pickup_warehouse}>
                <select
                  id="pickup"
                  value={pickup}
                  onChange={(e) => {
                    setPickup(e.target.value);
                    key.current = newKey();
                  }}
                  className={input}
                >
                  {config.pickup_points.map((p) => (
                    <option key={p.id} value={p.id}>
                      {localName(lang, p)}
                      {p.address ? ` · ${p.address}` : ""}
                    </option>
                  ))}
                </select>
              </TextField>
            ) : null}
          </fieldset>
          <fieldset className="grid gap-3 rounded-lg bg-surface p-4 shadow-tag sm:grid-cols-2">
            <legend className="px-1 font-semibold">{t("checkout.contact")}</legend>
            <TextField id="contact_name" label={t("checkout.name")} error={errors.contact_name}>
              <input id="contact_name" autoComplete="name" required value={form.contact_name} onChange={set("contact_name")} aria-invalid={Boolean(errors.contact_name)} className={input} />
            </TextField>
            <TextField id="contact_phone" label={t("checkout.phone")} error={errors.contact_phone}>
              <input id="contact_phone" type="tel" dir="ltr" autoComplete="tel" required value={form.contact_phone} onChange={set("contact_phone")} aria-invalid={Boolean(errors.contact_phone)} className={input} />
            </TextField>
            <div className="sm:col-span-2">
              <TextField id="contact_email" label={t("checkout.email")} error={errors.contact_email}>
                <input id="contact_email" type="email" dir="ltr" autoComplete="email" required value={form.contact_email} onChange={set("contact_email")} aria-invalid={Boolean(errors.contact_email)} className={input} />
              </TextField>
            </div>
          </fieldset>
          {method === "delivery" ? (
            <fieldset className="grid gap-3 rounded-lg bg-surface p-4 shadow-tag sm:grid-cols-2">
              <legend className="px-1 font-semibold">{t("checkout.address")}</legend>
              {zones.length > 0 ? (
                <div className="sm:col-span-2">
                  <TextField id="zone" label={t("checkout.zone")} error={errors.delivery_zone}>
                    <select
                      id="zone"
                      value={zone}
                      onChange={(e) => {
                        setZone(e.target.value);
                        key.current = newKey();
                      }}
                      className={input}
                    >
                      {zones.map((z) => (
                        <option key={z.id} value={z.id}>
                          {localName(lang, z)} · {formatMoney(lang, z.base_fee, config.currency)}
                          {z.free_over ? `${lang === "ar" ? "، " : ", "}${t("checkout.zoneFree", { over: formatMoney(lang, z.free_over, config.currency) })}` : ""}
                        </option>
                      ))}
                    </select>
                  </TextField>
                  {chosenZone ? (
                    <p className="mt-1 text-xs text-muted">
                      {lang === "ar" ? chosenZone.areas_ar || chosenZone.areas : chosenZone.areas}
                      {chosenZone.heavy_over_kg
                        ? ` ${t("checkout.zoneHeavy", { kg: formatQuantity(chosenZone.heavy_over_kg), fee: formatMoney(lang, chosenZone.heavy_fee, config.currency) })}`
                        : ""}
                    </p>
                  ) : null}
                </div>
              ) : null}
              <TextField id="area" label={t("checkout.area")}>
                <input id="area" autoComplete="address-level2" value={form.area} onChange={set("area")} className={input} />
              </TextField>
              <TextField id="street" label={t("checkout.street")}>
                <input id="street" autoComplete="address-line1" value={form.street} onChange={set("street")} className={input} />
              </TextField>
              <TextField id="building" label={t("checkout.building")}>
                <input id="building" autoComplete="address-line2" value={form.building} onChange={set("building")} className={input} />
              </TextField>
              <TextField id="details" label={t("checkout.details")}>
                <input id="details" value={form.details} onChange={set("details")} className={input} />
              </TextField>
            </fieldset>
          ) : null}
          <div className="rounded-lg bg-surface p-4 shadow-tag">
            <TextField id="note" label={t("checkout.note")} error={errors.note}>
              <textarea id="note" rows={2} value={form.note} onChange={set("note")} className={input} />
            </TextField>
          </div>
        </div>
        <aside className="space-y-3 rounded-lg bg-surface p-4 shadow-tag lg:self-start">
          <h2 className="font-semibold">{t("checkout.summary")}</h2>
          {quote.isPending ? (
            <p className="text-sm text-muted">{t("common.loading")}</p>
          ) : quote.error ? (
            <StoreNotice tone="danger">{shopErrorMessage(t, quote.error)}</StoreNotice>
          ) : q && q.lines.length === 0 ? (
            <p className="text-sm">{t("cart.empty")}</p>
          ) : q ? (
            <>
              <ul aria-busy={quoting} className="space-y-2 text-sm transition-opacity duration-150 aria-busy:opacity-60">
                {q.lines.map((l) => (
                  <li key={`${l.variant}-${l.unit}`} className="flex justify-between gap-3">
                    <span className="min-w-0">
                      {localName(lang, { name: l.name, name_ar: l.name_ar })} × {formatQuantity(l.quantity)} {unitName(lang, l.unit_info)}
                      {l.problem ? <span className="block text-danger">{t(`problem.${l.problem}`)}</span> : null}
                    </span>
                    <span className="shrink-0">{l.line_total ? formatMoney(lang, l.line_total, q.currency) : "—"}</span>
                  </li>
                ))}
              </ul>
              <dl aria-busy={quoting} className="space-y-1 border-t border-border pt-2 text-sm transition-opacity duration-150 aria-busy:opacity-60">
                <div className="flex justify-between">
                  <dt>{t("cart.subtotal")}</dt>
                  <dd>{formatMoney(lang, q.subtotal, q.currency)}</dd>
                </div>
                {method === "delivery" && q.delivery_fee !== null ? (
                  <div className="flex justify-between">
                    <dt>{t("checkout.delivery_fee")}</dt>
                    <dd>{Number(q.delivery_fee) === 0 ? t("checkout.free") : formatMoney(lang, q.delivery_fee, q.currency)}</dd>
                  </div>
                ) : null}
                <div className="flex justify-between text-base font-bold">
                  <dt>{t("checkout.total")}</dt>
                  <dd data-testid="checkout-total" aria-live="polite">{formatMoney(lang, q.total, q.currency)}</dd>
                </div>
              </dl>
              {q.problems.length > 0 ? (
                <StoreNotice tone="danger">
                  {t("checkout.fixCart")}{" "}
                  <Link href={`/${lang}/cart`} className="underline">
                    {t("nav.cart")}
                  </Link>
                </StoreNotice>
              ) : null}
            </>
          ) : null}
          {message ? <StoreNotice tone="danger">{message}</StoreNotice> : null}
          <button
            type="submit"
            disabled={!canPlace}
            className="w-full rounded-md bg-blue px-4 py-2.5 font-semibold text-white hover:bg-navy disabled:cursor-not-allowed disabled:opacity-60"
          >
            {placing ? t("checkout.placing") : t("checkout.placeOrder")}
          </button>
          <p className="text-xs text-muted">{t("checkout.payNotice", { minutes: config.payment_timeout_minutes })}</p>
        </aside>
      </div>
    </form>
  );
}
