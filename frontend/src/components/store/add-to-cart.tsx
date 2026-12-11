"use client";

import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";

import { isDecimal } from "@/lib/decimal";
import { translator, type Lang } from "@/lib/i18n";
import {
  cartWith,
  formatMoney,
  quantityStep,
  shopErrorMessage,
  unitName,
  useCart,
  useSaveCart,
  useShopAccount,
  type ProductDetail,
} from "@/lib/shop";

import { StockTag } from "./stock-gauge";
import { StoreNotice } from "./shell";

function variantLabel(attributes: Record<string, string>, sku: string): string {
  const values = Object.values(attributes);
  return values.length ? values.join(" · ") : sku;
}

/** Choose option, unit and quantity, then add to the server-side cart. */
export function AddToCart({ lang, product }: { lang: Lang; product: ProductDetail }) {
  const t = translator(lang);
  const cart = useCart();
  const account = useShopAccount();
  const save = useSaveCart();
  const [variantId, setVariantId] = useState(product.variants[0]?.id ?? "");
  const variant = product.variants.find((v) => v.id === variantId) ?? product.variants[0];
  const [unitId, setUnitId] = useState(variant?.units[0]?.id ?? "");
  const unit = variant?.units.find((u) => u.id === unitId) ?? variant?.units[0];
  const [quantity, setQuantity] = useState("1");
  const [state, setState] = useState<"idle" | "saving" | "added">("idle");
  const [error, setError] = useState<string | null>(null);
  // The button says "Added" for a moment; the line under it stays until the choice changes.
  const [confirming, setConfirming] = useState(false);

  useEffect(() => {
    if (!confirming) return;
    const timer = window.setTimeout(() => setConfirming(false), 1500);
    return () => window.clearTimeout(timer);
  }, [confirming]);

  if (!variant || !unit) return <StoreNotice tone="danger">{t("product.notFound")}</StoreNotice>;
  const places = unit.decimal_places;
  const validQuantity = isDecimal(quantity, places) && Number(quantity) > 0;

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!validQuantity || !variant || !unit) return;
    setState("saving");
    setError(null);
    try {
      await save(cartWith(cart.data, { variant: variant.id, unit: unit.id, quantity: quantity.trim() }, "add"));
      setState("added");
      setConfirming(true);
    } catch (err) {
      setError(shopErrorMessage(t, err));
      setState("idle");
    }
  }

  return (
    <form onSubmit={submit} className="tag-stock space-y-4 p-5 pe-10">
      <div className="flex items-baseline justify-between gap-3">
        <p className="text-3xl font-extrabold tabular-nums tracking-tight text-navy" data-testid="product-price">
          {formatMoney(lang, unit.price, product.currency)}
          <span className="ms-1 text-sm font-normal text-muted">{t("price.per", { unit: unitName(lang, unit) })}</span>
        </p>
        <StockTag lang={lang} stock={variant.stock} />
      </div>
      {product.variants.length > 1 ? (
        <div className="space-y-1">
          <label htmlFor="variant" className="block text-sm font-medium">
            {t("product.variant")}
          </label>
          <select
            id="variant"
            value={variant.id}
            onChange={(e) => {
              setVariantId(e.target.value);
              setUnitId("");
              setState("idle");
            }}
            className="w-full rounded-md border border-border bg-surface px-3 py-2 text-sm"
          >
            {product.variants.map((v) => (
              <option key={v.id} value={v.id}>
                {variantLabel(v.attributes, v.sku)}
              </option>
            ))}
          </select>
        </div>
      ) : null}
      <div className="grid grid-cols-2 gap-3">
        {variant.units.length > 1 ? (
          <div className="space-y-1">
            <label htmlFor="unit" className="block text-sm font-medium">
              {t("product.unit")}
            </label>
            <select
              id="unit"
              value={unit.id}
              onChange={(e) => {
                setUnitId(e.target.value);
                setState("idle");
              }}
              className="w-full rounded-md border border-border bg-surface px-3 py-2 text-sm"
            >
              {variant.units.map((u) => (
                <option key={u.id} value={u.id}>
                  {unitName(lang, u)} · {formatMoney(lang, u.price, product.currency)}
                </option>
              ))}
            </select>
          </div>
        ) : null}
        <div className="space-y-1">
          <label htmlFor="quantity" className="block text-sm font-medium">
            {t("product.quantity")}
          </label>
          <input
            id="quantity"
            inputMode={places > 0 ? "decimal" : "numeric"}
            type="number"
            min={quantityStep(places)}
            step={quantityStep(places)}
            value={quantity}
            onChange={(e) => {
              setQuantity(e.target.value);
              setState("idle");
            }}
            aria-invalid={!validQuantity}
            className="w-full rounded-md border border-border bg-surface px-3 py-2 text-sm aria-[invalid=true]:border-danger"
          />
        </div>
      </div>
      <button
        type="submit"
        disabled={!validQuantity || state === "saving" || variant.stock === "out_of_stock"}
        aria-busy={state === "saving"}
        className="inline-flex w-full items-center justify-center gap-2 rounded-md bg-blue px-4 py-2.5 font-semibold text-white transition-transform duration-150 ease-out active:scale-[0.97] hover:bg-navy disabled:cursor-not-allowed disabled:opacity-60"
      >
        {state === "saving" ? (
          t("product.adding")
        ) : confirming ? (
          <>
            <svg aria-hidden="true" viewBox="0 0 16 16" className="size-4" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
              <path d="M3 8.5 6.5 12 13 4.5" />
            </svg>
            {t("product.addedShort")}
          </>
        ) : (
          t("product.addToCart")
        )}
      </button>
      {/* Space is kept for this line so the page doesn't jump when it appears. */}
      <p aria-live="polite" className="min-h-5 text-sm text-success">
        {state === "added" ? (
          <>
            {t("product.added")}{" "}
            <Link href={`/${lang}/cart`} className="font-semibold text-navy underline">
              {t("product.viewCart")}
            </Link>
          </>
        ) : null}
      </p>
      {error ? <StoreNotice tone="danger">{error}</StoreNotice> : null}
      {account.data?.business_pricing ? <p className="text-xs text-muted">{t("product.businessPrice")}</p> : null}
    </form>
  );
}
