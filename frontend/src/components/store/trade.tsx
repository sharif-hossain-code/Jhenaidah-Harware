"use client";

/**
 * For returning trade buyers: "buy again" from the account's paid online orders, and
 * quick order by SKU or barcode. Prices and stock come from the server for the
 * signed-in account; the browser only adds the chosen lines to the cart, and checkout
 * prices everything again.
 */
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useId, useState, type FormEvent } from "react";

import { api } from "@/lib/api";
import { isDecimal } from "@/lib/decimal";
import { localName, translator, type Lang, type Translate } from "@/lib/i18n";
import {
  cartWithAll,
  linesToText,
  parseQuickOrder,
  QUICK_ORDER_MAX_LINES,
  westernDigits,
  type QuickCheckResult,
  type QuickInput,
} from "@/lib/quick-order";
import {
  formatMoney,
  formatQuantity,
  quantityStep,
  shopErrorMessage,
  unitName,
  useCart,
  useSaveCart,
  useShopAccount,
  type BuyAgainItem,
  type BuyAgainList,
  type CartInputLine,
} from "@/lib/shop";

import { StoreNotice } from "./shell";
import { StockTag } from "./stock-gauge";

export const BUY_AGAIN_KEY = ["shop", "buy-again"] as const;

function itemKey(item: { variant: string; unit: string | null }): string {
  return `${item.variant}|${item.unit ?? ""}`;
}

function orderedOn(lang: Lang, iso: string): string {
  return new Intl.DateTimeFormat(lang === "ar" ? "ar-QA" : "en-GB", { dateStyle: "medium", timeZone: "Asia/Qatar" }).format(new Date(iso));
}

function canAdd(item: BuyAgainItem): boolean {
  return item.unit_price !== null && item.stock !== "out_of_stock" && item.problem !== "no_price";
}

function CheckIcon() {
  return (
    <svg aria-hidden="true" viewBox="0 0 16 16" className="size-4" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
      <path d="M3 8.5 6.5 12 13 4.5" />
    </svg>
  );
}

/** Shows "Added" on one key for 1.5 s. */
function useAddedFlash() {
  const [added, setAdded] = useState<string | null>(null);
  useEffect(() => {
    if (!added) return;
    const timer = window.setTimeout(() => setAdded(null), 1500);
    return () => window.clearTimeout(timer);
  }, [added]);
  return [added, setAdded] as const;
}

function useBuyAgain(enabled: boolean) {
  return useQuery({
    queryKey: BUY_AGAIN_KEY,
    queryFn: () => api<BuyAgainList>("/shop/buy-again/"),
    enabled,
    staleTime: 60_000,
  });
}

/** The "Buy again" section of the account page: every past item, with quantities to change. */
export function BuyAgainSection({ lang }: { lang: Lang }) {
  const t = translator(lang);
  const list = useBuyAgain(true);
  const cart = useCart();
  const save = useSaveCart();
  const [quantities, setQuantities] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const [added, setAdded] = useAddedFlash();
  const [message, setMessage] = useState<{ tone: "success" | "danger"; text: string } | null>(null);

  if (list.isPending) return <p className="text-sm text-muted">{t("common.loading")}</p>;
  if (list.error) return <StoreNotice tone="danger">{shopErrorMessage(t, list.error)}</StoreNotice>;
  const items = list.data.results;
  if (items.length === 0) return <p className="text-sm text-muted">{t("again.empty")}</p>;

  const quantityOf = (item: BuyAgainItem) => quantities[itemKey(item)] ?? item.quantity;
  const valid = (item: BuyAgainItem) => {
    const q = westernDigits(quantityOf(item)).trim();
    return isDecimal(q, item.unit_info?.decimal_places ?? 0) && Number(q) > 0;
  };
  const ready = items.filter((i) => canAdd(i) && valid(i));

  async function addLines(key: string, lines: BuyAgainItem[]) {
    setBusy(key);
    setMessage(null);
    try {
      const adds: CartInputLine[] = lines.map((i) => ({ variant: i.variant, unit: i.unit, quantity: westernDigits(quantityOf(i)).trim() }));
      await save(cartWithAll(cart.data, adds));
      setAdded(key);
      setMessage({ tone: "success", text: t("again.added") });
    } catch (err) {
      setMessage({ tone: "danger", text: shopErrorMessage(t, err) });
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="space-y-3">
      <ul className="divide-y divide-border">
        {items.map((item) => {
          const key = itemKey(item);
          const name = localName(lang, item);
          const places = item.unit_info?.decimal_places ?? 0;
          const inputId = `again-${key}`;
          return (
            <li key={key} className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-2 py-3 sm:grid-cols-[minmax(0,1fr)_auto_auto]">
              <div className="min-w-0">
                <Link href={`/${lang}/p/${item.slug}`} className="font-medium text-navy hover:text-blue hover:underline">
                  {name}
                </Link>
                <p className="text-xs text-muted">
                  <span dir="ltr" className="font-mono">
                    {item.sku}
                  </span>
                  {" · "}
                  {t("again.last", { date: orderedOn(lang, item.last_ordered_at) })}
                  {item.times_ordered > 1 ? ` · ${t("again.times", { count: item.times_ordered })}` : null}
                </p>
                <p className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
                  <span className="font-semibold tabular-nums">
                    {item.unit_price !== null ? (
                      <>
                        {formatMoney(lang, item.unit_price, list.data.currency)}{" "}
                        <span className="font-normal text-muted">{t("price.per", { unit: unitName(lang, item.unit_info) })}</span>
                      </>
                    ) : (
                      <span className="font-normal text-muted">{t("again.noPrice")}</span>
                    )}
                  </span>
                  {item.stock ? <StockTag lang={lang} stock={item.stock} /> : null}
                </p>
              </div>
              <div className="flex items-center gap-2">
                <label htmlFor={inputId} className="sr-only">
                  {t("again.quantityOf", { name })}
                </label>
                <input
                  id={inputId}
                  inputMode={places > 0 ? "decimal" : "numeric"}
                  value={quantityOf(item)}
                  onChange={(e) => setQuantities((q) => ({ ...q, [key]: e.target.value }))}
                  aria-invalid={!valid(item)}
                  step={quantityStep(places)}
                  className="h-10 w-20 rounded-md border border-border bg-surface px-2 text-end text-sm tabular-nums aria-[invalid=true]:border-danger"
                />
                <span className="text-sm text-muted">{unitName(lang, item.unit_info)}</span>
              </div>
              <button
                type="button"
                onClick={() => addLines(key, [item])}
                disabled={!canAdd(item) || !valid(item) || busy !== null}
                className="col-span-2 inline-flex h-10 items-center justify-center gap-1.5 rounded-md border border-blue px-4 text-sm font-semibold text-blue transition-transform duration-150 ease-out hover:bg-blue hover:text-white active:scale-[0.97] disabled:cursor-not-allowed disabled:opacity-50 sm:col-span-1"
              >
                {added === key ? (
                  <>
                    <CheckIcon />
                    {t("product.addedShort")}
                  </>
                ) : (
                  t("again.add")
                )}
              </button>
            </li>
          );
        })}
      </ul>
      <div className="flex flex-wrap items-center gap-3">
        <button
          type="button"
          onClick={() => addLines("all", ready)}
          disabled={ready.length === 0 || busy !== null}
          aria-busy={busy === "all"}
          className="inline-flex h-11 items-center gap-2 rounded-md bg-blue px-5 font-semibold text-white transition-transform duration-150 ease-out hover:bg-navy active:scale-[0.97] disabled:cursor-not-allowed disabled:opacity-60"
        >
          {added === "all" ? <CheckIcon /> : null}
          {t("again.addAll", { count: ready.length })}
        </button>
        <p aria-live="polite" className="min-h-5 text-sm">
          {message ? (
            <span className={message.tone === "success" ? "text-success" : "text-danger"}>
              {message.text}{" "}
              {message.tone === "success" ? (
                <Link href={`/${lang}/cart`} className="font-semibold text-navy underline">
                  {t("product.viewCart")}
                </Link>
              ) : null}
            </span>
          ) : null}
        </p>
      </div>
    </div>
  );
}

/** A home-page row of past items for a signed-in shopper. Hidden for guests and new accounts. */
export function BuyAgainRow({ lang }: { lang: Lang }) {
  const t = translator(lang);
  const account = useShopAccount();
  const list = useBuyAgain(Boolean(account.data));
  const cart = useCart();
  const save = useSaveCart();
  const [busy, setBusy] = useState<string | null>(null);
  const [added, setAdded] = useAddedFlash();
  const [error, setError] = useState<string | null>(null);
  if (!account.data || !list.data || list.data.results.length === 0) return null;
  const currency = list.data.currency;

  async function add(item: BuyAgainItem) {
    const key = itemKey(item);
    setBusy(key);
    setError(null);
    try {
      await save(cartWithAll(cart.data, [{ variant: item.variant, unit: item.unit, quantity: item.quantity }]));
      setAdded(key);
    } catch (err) {
      setError(shopErrorMessage(t, err));
    } finally {
      setBusy(null);
    }
  }

  return (
    <section aria-labelledby="buy-again" className="space-y-3">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="buy-again" className="text-lg font-bold text-navy">
          {t("again.title")}
        </h2>
        <Link href={`/${lang}/account#buy-again-title`} className="text-sm font-semibold text-blue hover:underline">
          {t("again.seeAll")}
        </Link>
      </div>
      <ul className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {list.data.results.slice(0, 8).map((item) => {
          const key = itemKey(item);
          const name = localName(lang, item);
          const unit = unitName(lang, item.unit_info);
          return (
            <li key={key} className="flex flex-col gap-2 bg-surface p-3 shadow-tag">
              <Link href={`/${lang}/p/${item.slug}`} className="line-clamp-2 text-sm font-medium hover:text-blue">
                {name}
              </Link>
              <p className="text-sm font-semibold tabular-nums text-navy">
                {item.unit_price !== null ? formatMoney(lang, item.unit_price, currency) : t("again.noPrice")}
                <span className="ms-1 text-xs font-normal text-muted">{t("price.per", { unit })}</span>
              </p>
              {item.stock ? <StockTag lang={lang} stock={item.stock} /> : null}
              <button
                type="button"
                onClick={() => add(item)}
                disabled={!canAdd(item) || busy !== null}
                className="mt-auto inline-flex h-10 items-center justify-center gap-1.5 rounded-md border border-blue px-3 text-sm font-semibold text-blue transition-transform duration-150 ease-out hover:bg-blue hover:text-white active:scale-[0.97] disabled:cursor-not-allowed disabled:opacity-50"
              >
                {added === key ? (
                  <>
                    <CheckIcon />
                    {t("product.addedShort")}
                  </>
                ) : (
                  <>
                    {t("again.add")} <span className="tabular-nums">{formatQuantity(item.quantity)}</span> {unit}
                  </>
                )}
              </button>
            </li>
          );
        })}
      </ul>
      {error ? <StoreNotice tone="danger">{error}</StoreNotice> : null}
    </section>
  );
}

type Checked = QuickCheckResult["lines"][number];

function lineMessage(t: Translate, lang: Lang, line: Checked): string {
  const unit = unitName(lang, line.item?.unit_info ?? null) || line.unit_code;
  switch (line.error) {
    case "":
      return line.item?.problem === "insufficient_stock" ? t("quick.warn.stock") : t("quick.ready");
    case "invalid_quantity":
      return (line.item?.unit_info?.decimal_places ?? 0) === 0
        ? t("quick.err.invalid_quantity_whole", { unit })
        : t("quick.err.invalid_quantity", { unit });
    case "invalid_unit":
      return t("quick.err.invalid_unit", {
        unit: line.unit_code,
        units: (line.item?.units ?? []).map((u) => u.code).join(", "),
      });
    default:
      return t(`quick.err.${line.error}`);
  }
}

/** Quick order: paste or type SKU (or barcode) and quantity lines, check them, add the good ones. */
export function QuickOrder({ lang }: { lang: Lang }) {
  const t = translator(lang);
  const account = useShopAccount();
  const cart = useCart();
  const save = useSaveCart();
  const fieldId = useId();
  const [text, setText] = useState("");
  const [inputs, setInputs] = useState<QuickInput[]>([]);
  const [checkedText, setCheckedText] = useState<string | null>(null);
  const [result, setResult] = useState<QuickCheckResult | null>(null);
  const [state, setState] = useState<"idle" | "checking" | "adding">("idle");
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<{ count: number; all: boolean } | null>(null);

  const parsed = parseQuickOrder(text);
  const tooMany = parsed.length > QUICK_ORDER_MAX_LINES;
  const fresh = result !== null && checkedText === text;
  const ready = fresh ? result.lines.filter((l) => !l.error && l.item) : [];

  async function check(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setDone(null);
    if (parsed.length === 0) {
      setError(t("error.invalid_lines"));
      return;
    }
    if (tooMany) {
      setError(t("error.too_many_lines"));
      return;
    }
    setState("checking");
    try {
      const body = await api<QuickCheckResult>("/shop/quick-order/check/", { method: "POST", body: { lines: parsed } });
      setInputs(parsed);
      setResult(body);
      setCheckedText(text);
    } catch (err) {
      setError(shopErrorMessage(t, err));
    } finally {
      setState("idle");
    }
  }

  async function addReady() {
    if (!result || ready.length === 0) return;
    setState("adding");
    setError(null);
    try {
      const adds: CartInputLine[] = ready.map((l) => ({
        variant: l.item!.variant,
        unit: l.item!.unit ?? null,
        quantity: l.item!.quantity ?? "1",
      }));
      await save(cartWithAll(cart.data, adds));
      const left = result.lines.filter((l) => l.error || !l.item).map((l) => inputs[l.row]).filter(Boolean);
      setText(linesToText(left));
      setResult(null);
      setCheckedText(null);
      setDone({ count: adds.length, all: left.length === 0 });
    } catch (err) {
      setError(shopErrorMessage(t, err));
    } finally {
      setState("idle");
    }
  }

  return (
    <div className="space-y-5">
      <div className="space-y-2">
        <h1 className="text-2xl font-bold text-navy">{t("quick.title")}</h1>
        <p className="max-w-prose text-sm text-muted">{t("quick.intro")}</p>
      </div>

      <form onSubmit={check} className="space-y-3 rounded-lg bg-surface p-5 shadow-tag">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <label htmlFor={fieldId} className="block text-sm font-semibold">
            {t("quick.label")}
          </label>
          <span className={`text-xs tabular-nums ${tooMany ? "font-semibold text-danger" : "text-muted"}`}>
            {t("quick.lineCount", { count: parsed.length, max: QUICK_ORDER_MAX_LINES })}
          </span>
        </div>
        <textarea
          id={fieldId}
          value={text}
          onChange={(e) => {
            setText(e.target.value);
            setDone(null);
          }}
          rows={8}
          dir="ltr"
          spellCheck={false}
          autoCapitalize="characters"
          autoComplete="off"
          placeholder={"CEM-OPC-50 10\nTILE-6060-BG 4 box"}
          aria-describedby={`${fieldId}-hint`}
          aria-invalid={tooMany}
          className="block w-full rounded-md border border-border bg-surface px-3 py-2 font-mono text-sm placeholder:text-muted aria-[invalid=true]:border-danger"
        />
        <p id={`${fieldId}-hint`} className="text-xs text-muted">
          {t("quick.hint")}
        </p>
        <div className="flex flex-wrap items-center gap-3">
          <button
            type="submit"
            disabled={state !== "idle"}
            aria-busy={state === "checking"}
            className={`inline-flex h-11 items-center rounded-md px-5 font-semibold transition-transform duration-150 ease-out active:scale-[0.97] disabled:cursor-not-allowed disabled:opacity-60 ${
              fresh ? "border border-blue text-blue hover:bg-blue hover:text-white" : "bg-blue text-white hover:bg-navy"
            }`}
          >
            {state === "checking" ? t("quick.checking") : t("quick.check")}
          </button>
          {account.data?.business_pricing ? (
            <p className="text-xs text-muted">{t("quick.businessPrices")}</p>
          ) : !account.data && !account.isPending ? (
            <Link href={`/${lang}/account`} className="text-xs font-semibold text-blue hover:underline">
              {t("quick.signInForPrices")}
            </Link>
          ) : null}
        </div>
      </form>

      <div aria-live="polite" className="space-y-2">
        {error ? <StoreNotice tone="danger">{error}</StoreNotice> : null}
        {done ? (
          <StoreNotice tone="success">
            {t(done.all ? "quick.addedAll" : "quick.addedSome", { count: done.count })}{" "}
            <Link href={`/${lang}/cart`} className="font-semibold text-navy underline">
              {t("quick.viewCart")}
            </Link>
          </StoreNotice>
        ) : null}
      </div>

      {fresh ? (
        <section aria-labelledby="quick-results" className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 id="quick-results" className="text-lg font-bold text-navy">
              {t("quick.results")}{" "}
              <span className="text-sm font-normal text-muted">
                {t("quick.summary", { ok: result.ok_count, total: result.lines.length })}
              </span>
            </h2>
            <button
              type="button"
              onClick={addReady}
              disabled={ready.length === 0 || state !== "idle"}
              aria-busy={state === "adding"}
              className="inline-flex h-11 items-center rounded-md bg-gold px-5 font-bold text-navy transition-transform duration-150 ease-out hover:bg-[#f0b847] active:scale-[0.97] disabled:cursor-not-allowed disabled:opacity-60"
            >
              {state === "adding" ? t("quick.adding") : t("quick.addReady", { count: ready.length })}
            </button>
          </div>
          <ol className="divide-y divide-border rounded-lg bg-surface shadow-tag">
            {result.lines.map((line) => {
              const item = line.item;
              const bad = line.error !== "";
              const warn = !bad && item?.problem === "insufficient_stock";
              return (
                <li
                  key={line.row}
                  className={`grid grid-cols-[2rem_minmax(0,1fr)] gap-x-3 gap-y-1 p-3 sm:grid-cols-[2rem_minmax(0,1fr)_8rem_9rem] ${bad ? "bg-danger/5" : ""}`}
                >
                  <span className="text-sm tabular-nums text-muted" aria-label={t("quick.colLine")}>
                    {line.row + 1}
                  </span>
                  <div className="min-w-0">
                    {item?.slug ? (
                      <Link href={`/${lang}/p/${item.slug}`} className="font-medium text-navy hover:text-blue hover:underline">
                        {localName(lang, item)}
                      </Link>
                    ) : null}
                    <p className="font-mono text-xs text-muted" dir="ltr">
                      {line.code || "—"}
                    </p>
                    <p className={`mt-1 flex items-start gap-1.5 text-sm ${bad ? "text-danger" : warn ? "text-navy" : "text-success"}`}>
                      {!bad && !warn ? <CheckIcon /> : null}
                      <span>{lineMessage(t, lang, line)}</span>
                    </p>
                  </div>
                  <p className="col-start-2 text-sm tabular-nums sm:col-start-auto sm:text-end">
                    {item?.quantity ? (
                      <>
                        {formatQuantity(item.quantity)} {unitName(lang, item.unit_info ?? null)}
                      </>
                    ) : (
                      <span dir="ltr" className="text-muted">
                        {line.quantity_text} {line.unit_code}
                      </span>
                    )}
                    {item?.stock ? (
                      <span className="mt-1 block">
                        <StockTag lang={lang} stock={item.stock} />
                      </span>
                    ) : null}
                  </p>
                  <p className="col-start-2 text-sm tabular-nums sm:col-start-auto sm:text-end">
                    {item?.line_total ? (
                      <>
                        <span className="font-semibold">{formatMoney(lang, item.line_total, result.currency)}</span>
                        <span className="block text-xs text-muted">
                          {formatMoney(lang, item.unit_price, result.currency)} {t("price.per", { unit: unitName(lang, item.unit_info ?? null) })}
                        </span>
                      </>
                    ) : null}
                  </p>
                </li>
              );
            })}
          </ol>
        </section>
      ) : null}
    </div>
  );
}
