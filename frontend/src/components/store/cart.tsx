"use client";

import Link from "next/link";
import { useEffect, useState, type ReactNode } from "react";

import { isDecimal } from "@/lib/decimal";
import { localName, translator, type Lang } from "@/lib/i18n";
import {
  cartWith,
  cartWithUnit,
  formatMoney,
  formatQuantity,
  quantityStep,
  shopErrorMessage,
  unitName,
  useCart,
  useSaveCart,
  type Cart,
  type CartInputLine,
} from "@/lib/shop";

import { Recommended } from "./recommended";
import { StoreNotice } from "./shell";

type Line = Cart["lines"][number];

/** A line just removed, kept for a few seconds so it can be put back. */
type Removed = { name: string; index: number; line: CartInputLine };

function QuantityInput({ lang, line, onCommit }: { lang: Lang; line: Line; onCommit: (quantity: string) => void }) {
  const t = translator(lang);
  const [value, setValue] = useState(formatQuantity(line.quantity));
  const places = line.unit_info?.decimal_places ?? 0;
  const commit = () => {
    const v = value.trim();
    if (v !== formatQuantity(line.quantity) && isDecimal(v, places) && Number(v) > 0) onCommit(v);
    else setValue(formatQuantity(line.quantity));
  };
  return (
    <input
      type="number"
      aria-label={t("cart.quantityOf", { name: line.sku ?? "" })}
      min={quantityStep(places)}
      step={quantityStep(places)}
      value={value}
      onChange={(e) => setValue(e.target.value)}
      onBlur={commit}
      onKeyDown={(e) => {
        if (e.key === "Enter") commit();
      }}
      className="w-24 rounded-md border border-border bg-surface px-2 py-1.5 text-sm"
    />
  );
}

export function CartView({ lang }: { lang: Lang }) {
  const t = translator(lang);
  const cart = useCart();
  const save = useSaveCart();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [removed, setRemoved] = useState<Removed | null>(null);

  useEffect(() => {
    if (!removed) return;
    const timer = window.setTimeout(() => setRemoved(null), 5000);
    return () => window.clearTimeout(timer);
  }, [removed]);

  async function run(lines: Parameters<typeof save>[0]) {
    setBusy(true);
    setError(null);
    try {
      await save(lines);
    } catch (err) {
      setError(shopErrorMessage(t, err));
    } finally {
      setBusy(false);
    }
  }

  if (cart.isPending) return <p className="text-sm text-muted">{t("common.loading")}</p>;
  if (cart.error) return <StoreNotice tone="danger">{shopErrorMessage(t, cart.error)}</StoreNotice>;
  const c = cart.data;

  function remove(line: Line, index: number, name: string) {
    setRemoved({
      name,
      index,
      line: { variant: line.variant, unit: line.unit, quantity: line.quantity },
    });
    void run(cartWith(c, { variant: line.variant, unit: line.unit, quantity: "0" }, "set"));
  }

  function undo() {
    if (!removed) return;
    setRemoved(null);
    void run(cartWith(c, removed.line, "set"));
  }

  // Sits where the line was, so the list doesn't close up under the pointer straight away.
  const undoRow: ReactNode = removed ? (
    <li
      key="removed"
      role="status"
      className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-dashed border-border px-4 py-3 text-sm"
    >
      <span className="min-w-0 text-muted">{t("cart.removed", { name: removed.name })}</span>
      <button type="button" onClick={undo} disabled={busy} className="font-semibold text-blue hover:underline disabled:opacity-60">
        {t("cart.undo")}
      </button>
    </li>
  ) : null;

  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-bold text-navy">{t("cart.title")}</h1>
      {c.lines.length === 0 ? (
        <>
          {undoRow ? <ul>{undoRow}</ul> : null}
          <div className="rounded-lg bg-surface p-6 shadow-tag">
            <p>{t("cart.empty")}</p>
            <Link href={`/${lang}/search`} className="mt-3 inline-block text-blue hover:underline">
              {t("cart.continue")}
            </Link>
          </div>
        </>
      ) : (
        <div className="grid grid-cols-[minmax(0,1fr)] gap-4 lg:grid-cols-[minmax(0,1fr)_20rem]">
          <ul className="space-y-3 transition-opacity duration-150 aria-busy:opacity-60" aria-busy={busy}>
            {c.lines.flatMap((line, index) => {
              const name = localName(lang, { name: line.name, name_ar: line.name_ar }) || line.sku || "";
              const before = removed && removed.index === index ? [undoRow] : [];
              return [
                ...before,
                <li key={`${line.variant}-${line.unit}`} aria-label={line.sku ?? name} className="rounded-lg bg-surface p-4 shadow-tag">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0">
                      {line.slug ? (
                        <Link href={`/${lang}/p/${line.slug}`} className="font-semibold hover:text-blue">
                          {name}
                        </Link>
                      ) : (
                        <p className="font-semibold">{name}</p>
                      )}
                      <p className="font-mono text-xs text-muted" dir="ltr">
                        {line.sku}
                      </p>
                      {line.unit_price ? (
                        <p className="text-sm text-muted">
                          {formatMoney(lang, line.unit_price, c.currency)}{" "}
                          {t("price.per", {
                            unit: unitName(lang, line.unit_info),
                          })}
                        </p>
                      ) : null}
                      {line.problem ? <p className="mt-1 text-sm font-medium text-danger">{t(`problem.${line.problem}`)}</p> : null}
                    </div>
                    <p className="font-semibold" data-testid="line-total">
                      {line.line_total ? formatMoney(lang, line.line_total, c.currency) : "—"}
                    </p>
                  </div>
                  <div className="mt-3 flex flex-wrap items-center gap-3">
                    <QuantityInput
                      key={line.quantity}
                      lang={lang}
                      line={line}
                      onCommit={(q) =>
                        run(
                          cartWith(
                            c,
                            {
                              variant: line.variant,
                              unit: line.unit,
                              quantity: q,
                            },
                            "set",
                          ),
                        )
                      }
                    />
                    {line.units.length > 1 && line.unit ? (
                      <select
                        aria-label={t("cart.unitOf", { name: line.sku ?? "" })}
                        value={line.unit}
                        onChange={(e) => run(cartWithUnit(c, line.variant, line.unit, e.target.value))}
                        className="rounded-md border border-border bg-surface px-2 py-1.5 text-sm"
                      >
                        {line.units.map((u) => (
                          <option key={u.id} value={u.id}>
                            {unitName(lang, u)}
                          </option>
                        ))}
                      </select>
                    ) : null}
                    <button type="button" className="text-sm text-danger hover:underline" onClick={() => remove(line, index, name)}>
                      {t("cart.remove")}
                    </button>
                  </div>
                </li>,
              ];
            })}
            {removed && removed.index >= c.lines.length ? undoRow : null}
          </ul>
          <aside className="space-y-3 rounded-lg bg-surface p-4 shadow-tag lg:self-start">
            <div className="flex justify-between font-semibold">
              <span>{t("cart.subtotal")}</span>
              <span data-testid="cart-subtotal" aria-busy={busy} className="transition-opacity duration-150 aria-busy:opacity-60">
                {formatMoney(lang, c.subtotal, c.currency)}
              </span>
            </div>
            {c.delivery_fee !== null ? (
              <p className="text-xs text-muted">
                {c.free_delivery_over
                  ? t("cart.deliveryFrom", {
                      fee: formatMoney(lang, c.delivery_fee, c.currency),
                      over: formatMoney(lang, c.free_delivery_over, c.currency),
                    })
                  : t("cart.deliveryFee", {
                      fee: formatMoney(lang, c.delivery_fee, c.currency),
                    })}
              </p>
            ) : null}
            <p className="text-xs text-muted">{t("cart.serverPrices")}</p>
            {c.problems.length > 0 ? <StoreNotice tone="danger">{t("checkout.fixCart")}</StoreNotice> : null}
            {error ? <StoreNotice tone="danger">{error}</StoreNotice> : null}
            {c.problems.length > 0 ? (
              <span className="block w-full rounded-md bg-blue/50 px-4 py-2.5 text-center font-semibold text-white" aria-disabled>
                {t("cart.checkout")}
              </span>
            ) : (
              <Link href={`/${lang}/checkout`} className="block w-full rounded-md bg-blue px-4 py-2.5 text-center font-semibold text-white hover:bg-navy">
                {t("cart.checkout")}
              </Link>
            )}
          </aside>
        </div>
      )}
      {c.lines.length > 0 ? (
        <Recommended lang={lang} products={c.lines.flatMap((line) => (line.slug ? [line.slug] : []))} />
      ) : null}
    </div>
  );
}
