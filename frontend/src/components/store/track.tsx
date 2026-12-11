"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { api } from "@/lib/api";
import { translator, type Lang } from "@/lib/i18n";
import { shopErrorMessage } from "@/lib/shop";

import { StoreNotice } from "./shell";

const input = "w-full rounded-md border border-border bg-surface px-3 py-2 text-sm";

export function TrackOrder({ lang }: { lang: Lang }) {
  const t = translator(lang);
  const router = useRouter();
  const [number, setNumber] = useState("");
  const [email, setEmail] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const found = await api<{ number: string; key: string }>("/shop/orders/track/", {
        method: "POST",
        body: { number: number.trim().toUpperCase(), email: email.trim() },
      });
      router.push(`/${lang}/orders/${found.number}?key=${found.key}`);
    } catch (err) {
      setError(shopErrorMessage(t, err) === t("error.not_found") ? t("order.notFound") : shopErrorMessage(t, err));
      setBusy(false);
    }
  }
  return (
    <form onSubmit={submit} className="mx-auto max-w-md space-y-3 rounded-lg bg-surface p-5 shadow-tag">
      <h1 className="text-2xl font-bold text-navy">{t("track.title")}</h1>
      <p className="text-sm text-muted">{t("track.intro")}</p>
      <div className="space-y-1">
        <label htmlFor="track-number" className="block text-sm font-medium">
          {t("track.number")}
        </label>
        <input id="track-number" dir="ltr" required placeholder="WEB-000001" value={number} onChange={(e) => setNumber(e.target.value)} className={input} />
      </div>
      <div className="space-y-1">
        <label htmlFor="track-email" className="block text-sm font-medium">
          {t("checkout.email")}
        </label>
        <input id="track-email" type="email" dir="ltr" required value={email} onChange={(e) => setEmail(e.target.value)} className={input} />
      </div>
      {error ? <StoreNotice tone="danger">{error}</StoreNotice> : null}
      <button type="submit" disabled={busy} className="w-full rounded-md bg-blue px-4 py-2 font-semibold text-white hover:bg-navy disabled:opacity-60">
        {t("track.button")}
      </button>
    </form>
  );
}
