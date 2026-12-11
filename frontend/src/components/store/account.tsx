"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState, type FormEvent } from "react";

import { api, ApiError } from "@/lib/api";
import { formatStoreDate, translator, type Lang } from "@/lib/i18n";
import { ACCOUNT_KEY, CART_KEY, formatMoney, shopErrorMessage, type CustomerOrder, type ShopAccount } from "@/lib/shop";

import { OrderBadges } from "./order";
import { StoreNotice } from "./shell";
import { BuyAgainSection } from "./trade";

const input = "w-full rounded-md border border-border bg-surface px-3 py-2 text-sm aria-[invalid=true]:border-danger";

function useAfterSignIn(lang: Lang) {
  const client = useQueryClient();
  const router = useRouter();
  const next = useSearchParams().get("next");
  return async (account: ShopAccount) => {
    client.setQueryData(ACCOUNT_KEY, account);
    // Signing in merges the guest cart into the account's cart, and prices may change.
    await client.invalidateQueries({ queryKey: CART_KEY });
    await client.invalidateQueries({ queryKey: ["shop", "orders"] });
    if (next === "checkout") router.push(`/${lang}/checkout`);
  };
}

function SignInForm({ lang }: { lang: Lang }) {
  const t = translator(lang);
  const done = useAfterSignIn(lang);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await done(await api<ShopAccount>("/shop/account/login/", { method: "POST", body: { email, password } }));
    } catch (err) {
      setError(shopErrorMessage(t, err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <form onSubmit={submit} className="space-y-3 rounded-lg bg-surface p-5 shadow-tag" aria-labelledby="signin-title">
      <h2 id="signin-title" className="text-lg font-semibold">
        {t("account.signIn")}
      </h2>
      <p className="text-sm text-muted">{t("account.signInIntro")}</p>
      <div className="space-y-1">
        <label htmlFor="login-email" className="block text-sm font-medium">
          {t("checkout.email")}
        </label>
        <input id="login-email" type="email" dir="ltr" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} className={input} />
      </div>
      <div className="space-y-1">
        <label htmlFor="login-password" className="block text-sm font-medium">
          {t("account.password")}
        </label>
        <input id="login-password" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} className={input} />
      </div>
      {error ? <StoreNotice tone="danger">{error}</StoreNotice> : null}
      <button type="submit" disabled={busy} className="w-full rounded-md bg-blue px-4 py-2 font-semibold text-white hover:bg-navy disabled:opacity-60">
        {t("account.signIn")}
      </button>
    </form>
  );
}

function RegisterForm({ lang }: { lang: Lang }) {
  const t = translator(lang);
  const done = useAfterSignIn(lang);
  const [form, setForm] = useState({ name: "", email: "", phone: "", password: "" });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof form) => (e: { target: { value: string } }) => setForm((f) => ({ ...f, [k]: e.target.value }));
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setErrors({});
    setError(null);
    try {
      await done(await api<ShopAccount>("/shop/account/register/", { method: "POST", body: { ...form, preferred_language: lang } }));
    } catch (err) {
      if (err instanceof ApiError && err.status === 400) setErrors(err.fieldErrors());
      else setError(shopErrorMessage(t, err));
    } finally {
      setBusy(false);
    }
  }
  const field = (k: keyof typeof form, label: string, type = "text", auto = "") => (
    <div className="space-y-1">
      <label htmlFor={`reg-${k}`} className="block text-sm font-medium">
        {label}
      </label>
      <input
        id={`reg-${k}`}
        type={type}
        dir={type === "email" || type === "tel" ? "ltr" : undefined}
        autoComplete={auto || undefined}
        required={k !== "phone"}
        value={form[k]}
        onChange={set(k)}
        aria-invalid={Boolean(errors[k])}
        aria-describedby={errors[k] ? `reg-${k}-error` : undefined}
        className={input}
      />
      {errors[k] ? (
        <p id={`reg-${k}-error`} role="alert" className="text-sm text-danger">
          {errors[k]}
        </p>
      ) : null}
    </div>
  );
  return (
    <form onSubmit={submit} className="space-y-3 rounded-lg bg-surface p-5 shadow-tag" aria-labelledby="register-title">
      <h2 id="register-title" className="text-lg font-semibold">
        {t("account.register")}
      </h2>
      <p className="text-sm text-muted">{t("account.registerIntro")}</p>
      {field("name", t("checkout.name"), "text", "name")}
      {field("email", t("checkout.email"), "email", "email")}
      {field("phone", `${t("checkout.phone")} (${t("common.optional")})`, "tel", "tel")}
      {field("password", t("account.password"), "password", "new-password")}
      {error ? <StoreNotice tone="danger">{error}</StoreNotice> : null}
      <button type="submit" disabled={busy} className="w-full rounded-md bg-navy px-4 py-2 font-semibold text-white hover:bg-blue disabled:opacity-60">
        {t("account.createButton")}
      </button>
    </form>
  );
}

function MyOrders({ lang }: { lang: Lang }) {
  const t = translator(lang);
  const orders = useQuery({ queryKey: ["shop", "orders"], queryFn: () => api<CustomerOrder[]>("/shop/orders/") });
  if (orders.isPending) return <p className="text-sm text-muted">{t("common.loading")}</p>;
  if (orders.error) return <StoreNotice tone="danger">{shopErrorMessage(t, orders.error)}</StoreNotice>;
  if (orders.data.length === 0) return <p className="text-sm text-muted">{t("account.noOrders")}</p>;
  return (
    <ul className="space-y-2">
      {orders.data.map((o) => (
        <li key={o.number}>
          <Link href={`/${lang}/orders/${o.number}`} className="block rounded-lg border border-border p-3 hover:border-blue">
            <span className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-mono font-semibold" dir="ltr">
                {o.number}
              </span>
              <span className="font-semibold">{formatMoney(lang, o.total, o.currency)}</span>
            </span>
            <span className="mt-1 block text-xs text-muted">{formatStoreDate(lang, o.created_at)}</span>
            <span className="mt-2 block">
              <OrderBadges lang={lang} order={o} />
            </span>
          </Link>
        </li>
      ))}
    </ul>
  );
}

function Profile({ lang, account }: { lang: Lang; account: ShopAccount }) {
  const t = translator(lang);
  const client = useQueryClient();
  const router = useRouter();
  const [name, setName] = useState(account.name);
  const [phone, setPhone] = useState(account.phone);
  const [language, setLanguage] = useState<Lang>(account.preferred_language);
  const [status, setStatus] = useState<string | null>(null);
  async function save(e: FormEvent) {
    e.preventDefault();
    try {
      client.setQueryData(
        ACCOUNT_KEY,
        await api<ShopAccount>("/shop/account/", { method: "PATCH", body: { name, phone, preferred_language: language } }),
      );
      setStatus(t("account.saved"));
    } catch (err) {
      setStatus(shopErrorMessage(t, err));
    }
  }
  async function signOut() {
    await api("/shop/account/logout/", { method: "POST" });
    client.setQueryData(ACCOUNT_KEY, null);
    await client.invalidateQueries({ queryKey: ["shop"] });
    router.refresh();
  }
  return (
    <form onSubmit={save} className="space-y-3 rounded-lg bg-surface p-5 shadow-tag">
      <h2 className="text-lg font-semibold">{t("account.details")}</h2>
      <p className="text-sm text-muted" dir="ltr">
        {account.email}
      </p>
      {account.business_pricing ? <StoreNotice tone="success">{t("account.business")}</StoreNotice> : null}
      <div className="space-y-1">
        <label htmlFor="acc-name" className="block text-sm font-medium">
          {t("checkout.name")}
        </label>
        <input id="acc-name" value={name} onChange={(e) => setName(e.target.value)} className={input} />
      </div>
      <div className="space-y-1">
        <label htmlFor="acc-phone" className="block text-sm font-medium">
          {t("checkout.phone")}
        </label>
        <input id="acc-phone" type="tel" dir="ltr" value={phone} onChange={(e) => setPhone(e.target.value)} className={input} />
      </div>
      <div className="space-y-1">
        <label htmlFor="acc-lang" className="block text-sm font-medium">
          {t("account.language")}
        </label>
        <select id="acc-lang" value={language} onChange={(e) => setLanguage(e.target.value as Lang)} className={input}>
          <option value="en">English</option>
          <option value="ar">العربية</option>
        </select>
      </div>
      {status ? <p role="status" className="text-sm">{status}</p> : null}
      <div className="flex flex-wrap gap-2">
        <button type="submit" className="rounded-md bg-blue px-4 py-2 text-sm font-semibold text-white hover:bg-navy">
          {t("account.save")}
        </button>
        <button type="button" onClick={signOut} className="rounded-md border border-border px-4 py-2 text-sm">
          {t("account.signOut")}
        </button>
      </div>
    </form>
  );
}

export function AccountPage({ lang }: { lang: Lang }) {
  const t = translator(lang);
  const account = useQuery({
    queryKey: ACCOUNT_KEY,
    queryFn: async () => (await api<ShopAccount | undefined>("/shop/account/")) ?? null,
  });
  if (account.isPending) return <p className="text-sm text-muted">{t("common.loading")}</p>;
  if (account.error) return <StoreNotice tone="danger">{shopErrorMessage(t, account.error)}</StoreNotice>;
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-bold text-navy">{t("account.title")}</h1>
      {account.data ? (
        <div className="grid grid-cols-[minmax(0,1fr)] gap-4 md:grid-cols-[20rem_minmax(0,1fr)]">
          <Profile lang={lang} account={account.data} />
          <section aria-labelledby="orders-title" className="rounded-lg bg-surface p-5 shadow-tag">
            <h2 id="orders-title" className="mb-3 text-lg font-semibold">
              {t("account.orders")}
            </h2>
            <MyOrders lang={lang} />
          </section>
          <section aria-labelledby="buy-again-title" className="rounded-lg bg-surface p-5 shadow-tag md:col-span-2">
            <div className="mb-1 flex flex-wrap items-baseline justify-between gap-2">
              <h2 id="buy-again-title" className="scroll-mt-20 text-lg font-semibold">
                {t("again.title")}
              </h2>
              <Link href={`/${lang}/quick-order`} className="text-sm font-semibold text-blue hover:underline">
                {t("nav.quickOrder")}
              </Link>
            </div>
            <p className="mb-3 text-sm text-muted">{t("again.intro")}</p>
            <BuyAgainSection lang={lang} />
          </section>
        </div>
      ) : (
        <div className="grid grid-cols-[minmax(0,1fr)] gap-4 md:grid-cols-2">
          <SignInForm lang={lang} />
          <RegisterForm lang={lang} />
        </div>
      )}
    </div>
  );
}
