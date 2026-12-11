"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useMemo, useState, type FormEvent } from "react";

import { api } from "@/lib/api";
import { localName, productCount, translator, type Lang } from "@/lib/i18n";
import { formatMoney, shopErrorMessage, unitName, type ProductCard, type ProductList, type ShopCategory } from "@/lib/shop";
import { bayLetters, topLevel } from "@/lib/yard";

import { RecentlyViewed } from "./recently-viewed";
import { SearchBox } from "./search-box";
import { StockTag } from "./stock-gauge";
import { BuyAgainRow } from "./trade";

import { StoreNotice } from "./shell";

/** The bay letter chip: navy plate with the letter in white. */
export function BayChip({ letter, className = "" }: { letter: string; className?: string }) {
  if (!letter) return null;
  return (
    <span aria-hidden className={`inline-flex h-7 min-w-7 items-center justify-center bg-plate px-1 text-sm font-extrabold text-white ${className}`}>
      {letter}
    </span>
  );
}

/** Categories with their bay letters, shared by the home page, listings and search. */
export function useYard() {
  const categories = useCategories();
  const letters = useMemo(() => bayLetters(categories.data ?? []), [categories.data]);
  return { categories, letters };
}

/** A product as a shelf-edge tag: bay, name, price per unit, and the stock gauge. */
export function ProductTile({ lang, product, letter = "" }: { lang: Lang; product: ProductCard; letter?: string }) {
  const t = translator(lang);
  const name = localName(lang, product);
  return (
    <li className="flex">
      <Link href={`/${lang}/p/${product.slug}`} className="tag-stock group flex w-full flex-col transition-shadow duration-200 ease-out-expo hover:shadow-lift">
        {product.image ? (
          <div className="aspect-[4/3] overflow-hidden border-b border-rule bg-yard">
            {/* eslint-disable-next-line @next/next/no-img-element -- product media is served from the backend's storage */}
            <img src={product.image.url} alt={product.image.alt} className="h-full w-full object-cover" loading="lazy" decoding="async" />
          </div>
        ) : null}
        <div className="flex flex-1 flex-col gap-2 p-4 pe-8">
          <div className="flex items-start gap-2">
            <BayChip letter={letter} />
            <div className="min-w-0">
              {product.brand ? <p className="truncate text-xs text-muted">{product.brand}</p> : null}
              <h3 className="text-sm font-semibold leading-snug text-foreground group-hover:text-blue">{name}</h3>
            </div>
          </div>
          <div className="mt-auto border-t border-dashed border-rule pt-3">
            <p className="leading-none">
              {product.price_from ? <span className="me-1 text-xs text-muted">{t("price.from")}</span> : null}
              <span className="text-2xl font-extrabold tabular-nums tracking-tight text-navy">{formatMoney(lang, product.price, product.currency)}</span>
            </p>
            <p className="mt-1 text-xs text-muted">{t("price.per", { unit: unitName(lang, product.unit) })}</p>
            <div className="mt-2">
              <StockTag lang={lang} stock={product.stock} />
            </div>
          </div>
        </div>
      </Link>
    </li>
  );
}

export function ProductGrid({ lang, products, letters }: { lang: Lang; products: ProductCard[]; letters?: Map<string, string> }) {
  return (
    <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
      {products.map((p) => (
        <ProductTile key={p.slug} lang={lang} product={p} letter={p.category ? (letters?.get(p.category.slug) ?? "") : ""} />
      ))}
    </ul>
  );
}

export function useCategories() {
  return useQuery({
    queryKey: ["shop", "categories"],
    queryFn: () => api<ShopCategory[]>("/shop/categories/"),
    staleTime: 300_000,
  });
}

const SORTS = ["relevance", "name", "price_asc", "price_desc", "newest"] as const;

function priceLabel(lang: Lang, t: ReturnType<typeof translator>, min: string, max: string, currency = "QAR"): string {
  const money = (v: string) => formatMoney(lang, v, currency);
  if (min && max) return `${money(min)} – ${money(max)}`;
  if (min) return t("filters.priceFrom", { price: money(min) });
  return t("filters.priceUpTo", { price: money(max) });
}

const PRICE = /^\d{0,7}(\.\d{0,2})?$/;

/** Lowest and highest unit price. Applied with the button (or Enter), not on every key. */
function PriceRange({
  lang,
  min,
  max,
  range,
  onApply,
}: {
  lang: Lang;
  min: string;
  max: string;
  range: { min: string; max: string } | null;
  onApply: (min: string, max: string) => void;
}) {
  const t = translator(lang);
  const [lo, setLo] = useState(min);
  const [hi, setHi] = useState(max);
  const valid = PRICE.test(lo) && PRICE.test(hi) && !(lo && hi && Number(lo) > Number(hi));
  function submit(e: FormEvent) {
    e.preventDefault();
    if (valid) onApply(lo.trim(), hi.trim());
  }
  const field = "h-10 w-full min-w-0 rounded-md border border-border bg-surface px-2 text-sm tabular-nums aria-[invalid=true]:border-danger";
  return (
    <form onSubmit={submit} className="space-y-1.5" aria-labelledby="price-legend">
      <p id="price-legend" className="text-sm font-medium">
        {t("filters.price")}
      </p>
      <div className="flex items-center gap-2">
        <label className="sr-only" htmlFor="price-min">
          {t("filters.priceMin")}
        </label>
        <input
          id="price-min"
          inputMode="decimal"
          value={lo}
          onChange={(e) => setLo(e.target.value)}
          placeholder={range ? String(Math.floor(Number(range.min))) : t("filters.priceMin")}
          aria-invalid={!valid}
          className={field}
        />
        <span aria-hidden className="text-muted">
          –
        </span>
        <label className="sr-only" htmlFor="price-max">
          {t("filters.priceMax")}
        </label>
        <input
          id="price-max"
          inputMode="decimal"
          value={hi}
          onChange={(e) => setHi(e.target.value)}
          placeholder={range ? String(Math.ceil(Number(range.max))) : t("filters.priceMax")}
          aria-invalid={!valid}
          className={field}
        />
      </div>
      <button
        type="submit"
        disabled={!valid}
        className="h-9 w-full rounded-md border border-navy text-sm font-semibold text-navy hover:bg-navy hover:text-white disabled:opacity-50"
      >
        {t("filters.apply")}
      </button>
    </form>
  );
}

/** Product listing with filters and sorting kept in the address bar, so results can be shared. */
export function ProductBrowser({ lang, category, title }: { lang: Lang; category?: string; title?: string }) {
  const t = translator(lang);
  const router = useRouter();
  const pathname = usePathname();
  const search = useSearchParams();
  const q = search.get("q") ?? "";
  const sort = search.get("sort") ?? (q ? "relevance" : "name");
  // On the search page a category can be picked from the results; on a category page it is the page.
  const pickedCategory = category ? undefined : (search.get("category") ?? undefined);
  const brands = (search.get("brand") ?? "").split("|").filter(Boolean);
  const inStock = search.get("in_stock") === "1";
  const minPrice = search.get("min_price") ?? "";
  const maxPrice = search.get("max_price") ?? "";
  const page = Math.max(1, Number(search.get("page") ?? "1") || 1);
  const params: Record<string, string | undefined> = {
    category: category ?? pickedCategory,
    q: q || undefined,
    sort,
    brand: brands.length ? brands.join("|") : undefined,
    in_stock: inStock ? "true" : undefined,
    min_price: minPrice || undefined,
    max_price: maxPrice || undefined,
    page: String(page),
    page_size: "24",
  };
  const list = useQuery({
    queryKey: ["shop", "products", params],
    queryFn: () => api<ProductList>("/shop/products/", { params }),
    // A filter change keeps the current shelf on screen, dimmed, instead of a blank "Loading…".
    placeholderData: keepPreviousData,
  });
  const { categories, letters } = useYard();
  const [filtersOpen, setFiltersOpen] = useState(false);

  function update(changes: Record<string, string | null>) {
    const next = new URLSearchParams(search.toString());
    for (const [k, v] of Object.entries(changes)) {
      if (v) next.set(k, v);
      else next.delete(k);
    }
    if (!("page" in changes)) next.delete("page");
    const qs = next.toString();
    router.replace(`${pathname}${qs ? `?${qs}` : ""}`, { scroll: false });
  }

  const heading = title ?? (list.data?.category ? localName(lang, list.data.category) : q ? t("search.resultsFor", { q }) : t("products.all"));
  const children = (categories.data ?? []).filter((c) => (category ? c.parent === category : c.parent === null));
  const pages = list.data ? Math.max(1, Math.ceil(list.data.count / list.data.page_size)) : 1;

  const bay = category ? (letters.get(category) ?? "") : "";
  // The filters in force, each removable on its own.
  const pickedName = list.data?.facets.categories?.find((c) => c.slug === pickedCategory);
  const applied: {
    key: string;
    label: string;
    clear: Record<string, string | null>;
  }[] = [
    ...(pickedCategory
      ? [
          {
            key: "category",
            label: pickedName ? localName(lang, pickedName) : pickedCategory,
            clear: { category: null },
          },
        ]
      : []),
    ...brands.map((b) => ({
      key: `brand-${b}`,
      label: b,
      clear: { brand: brands.filter((x) => x !== b).join("|") || null },
    })),
    ...(minPrice || maxPrice
      ? [
          {
            key: "price",
            label: priceLabel(lang, t, minPrice, maxPrice, list.data?.results[0]?.currency),
            clear: { min_price: null, max_price: null },
          },
        ]
      : []),
    ...(inStock
      ? [
          {
            key: "stock",
            label: t("filters.inStock"),
            clear: { in_stock: null },
          },
        ]
      : []),
  ];
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-4 border-b-4 border-gold bg-plate px-5 py-5 text-white">
        <div className="flex min-w-0 items-center gap-4">
          {bay ? (
            <span aria-hidden className="text-6xl font-extrabold leading-none tracking-tight sm:text-7xl">
              {bay}
            </span>
          ) : null}
          <div className="min-w-0">
            <h1 className="text-2xl font-bold sm:text-3xl">{heading}</h1>
            {list.data ? <p className="mt-1 text-sm text-white/80">{productCount(t, list.data.count)}</p> : null}
          </div>
        </div>
        <div className="flex items-center gap-2">
          <label htmlFor="sort" className="text-sm text-white/80">
            {t("products.sort")}
          </label>
          <select
            id="sort"
            value={sort}
            onChange={(e) => update({ sort: e.target.value })}
            className="h-10 rounded-md border-0 bg-white px-2 text-sm text-foreground"
          >
            {SORTS.filter((s) => s !== "relevance" || q).map((s) => (
              <option key={s} value={s}>
                {t(`sort.${s}`)}
              </option>
            ))}
          </select>
        </div>
      </div>
      {children.length > 0 ? (
        <nav aria-label={t("nav.categories")}>
          <ul className="flex flex-wrap gap-2">
            {children.map((c) => (
              <li key={c.slug}>
                <Link
                  href={`/${lang}/c/${c.slug}`}
                  className="inline-flex h-10 items-center gap-2 bg-surface px-3 text-sm font-medium shadow-tag hover:text-blue hover:shadow-lift"
                >
                  {localName(lang, c)} <span className="text-xs tabular-nums text-muted">{c.product_count}</span>
                </Link>
              </li>
            ))}
          </ul>
        </nav>
      ) : null}
      <div className="grid grid-cols-[minmax(0,1fr)] gap-4 md:grid-cols-[13rem_minmax(0,1fr)]">
        <div className="md:hidden">
          <button
            type="button"
            aria-expanded={filtersOpen}
            aria-controls="shop-filters"
            onClick={() => setFiltersOpen((o) => !o)}
            className="inline-flex h-11 w-full items-center justify-center gap-2 rounded-md border border-border bg-surface px-4 text-sm font-semibold shadow-tag"
          >
            {t("filters.title")}
            {applied.length ? <span className="min-w-6 bg-navy px-1.5 text-xs tabular-nums text-white">{applied.length}</span> : null}
          </button>
        </div>
        <aside
          id="shop-filters"
          aria-label={t("filters.title")}
          className={`${filtersOpen ? "block" : "hidden"} space-y-5 rounded-lg bg-surface p-4 shadow-tag md:block md:self-start`}
        >
          <h2 className="text-sm font-semibold">{t("filters.title")}</h2>
          {!category && q && (list.data?.facets.categories?.length ?? 0) > 1 ? (
            <fieldset className="space-y-1.5">
              <legend className="mb-1 text-sm font-medium">{t("filters.category")}</legend>
              {list.data!.facets.categories!.map((c) => (
                <label key={c.slug} className="flex items-center gap-2 text-sm">
                  <input
                    type="radio"
                    name="shop-category"
                    checked={pickedCategory === c.slug}
                    onChange={() => update({ category: c.slug })}
                    className="size-4 accent-blue"
                  />
                  <span className="min-w-0 flex-1 truncate">{localName(lang, c)}</span>
                  <span className="text-xs tabular-nums text-muted">{c.count}</span>
                </label>
              ))}
            </fieldset>
          ) : null}
          {(list.data?.facets.brands.length ?? 0) > 0 ? (
            <fieldset className="space-y-1.5">
              <legend className="mb-1 text-sm font-medium">{t("filters.brand")}</legend>
              {list.data!.facets.brands.map((b) => (
                <label key={b.name} className="flex items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    checked={brands.includes(b.name)}
                    onChange={(e) =>
                      update({
                        brand: (e.target.checked ? [...brands, b.name] : brands.filter((x) => x !== b.name)).join("|") || null,
                      })
                    }
                    className="size-4 accent-blue"
                  />
                  <span className="min-w-0 flex-1 truncate">{b.name}</span>
                  <span className="text-xs tabular-nums text-muted">{b.count}</span>
                </label>
              ))}
            </fieldset>
          ) : null}
          <PriceRange
            key={`${minPrice}-${maxPrice}`}
            lang={lang}
            min={minPrice}
            max={maxPrice}
            range={list.data?.facets.price ?? null}
            onApply={(lo, hi) => update({ min_price: lo || null, max_price: hi || null })}
          />
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={inStock} onChange={(e) => update({ in_stock: e.target.checked ? "1" : null })} className="size-4 accent-blue" />
            {t("filters.inStock")}
          </label>
          {list.data ? (
            <button type="button" onClick={() => setFiltersOpen(false)} className="h-11 w-full rounded-md bg-blue text-sm font-semibold text-white md:hidden">
              {t("filters.show", { count: list.data.count })}
            </button>
          ) : null}
        </aside>
        <section aria-busy={list.isFetching} className="space-y-3">
          {list.data?.corrected_query ? (
            <p className="text-sm" role="status">
              {t("search.corrected", { q, fixed: list.data.corrected_query })}
            </p>
          ) : null}
          {applied.length ? (
            <ul aria-label={t("filters.applied")} className="flex flex-wrap items-center gap-2">
              {applied.map((a) => (
                <li key={a.key}>
                  <button
                    type="button"
                    onClick={() => update(a.clear)}
                    className="inline-flex h-9 items-center gap-1.5 rounded-full border border-border bg-surface ps-3 pe-2 text-sm hover:border-navy"
                  >
                    {a.label}
                    <span aria-hidden className="text-base leading-none text-muted">
                      ×
                    </span>
                    <span className="sr-only">{t("filters.remove")}</span>
                  </button>
                </li>
              ))}
              {applied.length > 1 ? (
                <li>
                  <button
                    type="button"
                    className="text-sm font-semibold text-blue hover:underline"
                    onClick={() =>
                      update({
                        brand: null,
                        in_stock: null,
                        min_price: null,
                        max_price: null,
                        category: null,
                      })
                    }
                  >
                    {t("filters.clear")}
                  </button>
                </li>
              ) : null}
            </ul>
          ) : null}
          {list.isPending ? (
            <p className="py-6 text-sm text-muted">{t("common.loading")}</p>
          ) : list.error ? (
            <StoreNotice tone="danger">{shopErrorMessage(t, list.error)}</StoreNotice>
          ) : list.data.results.length === 0 ? (
            <p className="tag-stock p-6 text-sm text-muted">{t("products.none")}</p>
          ) : (
            <>
              <div className={`transition-opacity duration-150 ${list.isPlaceholderData ? "opacity-60" : ""}`}>
                <ProductGrid lang={lang} products={list.data.results} letters={letters} />
              </div>
              {pages > 1 ? (
                <nav aria-label={t("pager.page", { page, pages })} className="mt-4 flex items-center justify-center gap-3 text-sm">
                  <button
                    type="button"
                    disabled={page <= 1}
                    onClick={() => update({ page: String(page - 1) })}
                    className="rounded border border-border bg-surface px-3 py-1.5 disabled:opacity-50"
                  >
                    {t("pager.previous")}
                  </button>
                  <span>{t("pager.page", { page, pages })}</span>
                  <button
                    type="button"
                    disabled={page >= pages}
                    onClick={() => update({ page: String(page + 1) })}
                    className="rounded border border-border bg-surface px-3 py-1.5 disabled:opacity-50"
                  >
                    {t("pager.next")}
                  </button>
                </nav>
              ) : null}
            </>
          )}
        </section>
      </div>
    </div>
  );
}

/** Home page: the search gate, the yard's bays, and what is new on the shelves. */
export function StoreHome({ lang }: { lang: Lang }) {
  const t = translator(lang);
  const other: Lang = lang === "ar" ? "en" : "ar";
  const { categories, letters } = useYard();
  const stock = useQuery({
    queryKey: ["shop", "products", { sort: "newest", page_size: "48" }],
    queryFn: () =>
      api<ProductList>("/shop/products/", {
        params: { sort: "newest", page_size: "48" },
      }),
  });
  const bays = (categories.data ?? []).filter((c) => c.parent === null);
  // Top sellers per bay: one request for the newest shelf, grouped by each product's bay.
  const top = topLevel(categories.data ?? []);
  const byBay = new Map<string, ProductCard[]>();
  for (const p of stock.data?.results ?? []) {
    const bay = p.category ? top.get(p.category.slug) : undefined;
    if (!bay) continue;
    const list = byBay.get(bay) ?? [];
    if (list.length < 3) list.push(p);
    byBay.set(bay, list);
  }
  return (
    <div className="space-y-12">
      <section aria-labelledby="gate" className="pt-4 sm:pt-8">
        <h1 id="gate" className="max-w-4xl text-4xl font-extrabold leading-[1.02] tracking-tight text-navy text-balance sm:text-6xl">
          {t("home.gateTitle")}
        </h1>
        <p className="mt-4 max-w-2xl text-lg text-foreground/80">{t("home.gateLead")}</p>
        <SearchBox lang={lang} variant="gate" className="mt-7 max-w-4xl" />
      </section>

      <section aria-labelledby="bays">
        <div className="mb-4 flex items-baseline justify-between gap-4">
          <h2 id="bays" className="text-xl font-bold text-navy">
            {t("home.bays")}
          </h2>
          <Link href={`/${lang}/search`} className="text-sm font-semibold text-blue hover:underline">
            {t("home.viewAll")}
          </Link>
        </div>
        {categories.error ? (
          <StoreNotice tone="danger">{shopErrorMessage(t, categories.error)}</StoreNotice>
        ) : (
          <ul className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5" aria-busy={categories.isPending}>
            {/* Empty plates hold the row's height while the bays load, so nothing below jumps. */}
            {categories.isPending
              ? Array.from({ length: 5 }, (_, i) => (
                  <li
                    key={i}
                    aria-hidden
                    className="min-h-44 border-b-[6px] last:odd:col-span-2 md:last:odd:col-span-1 border-gold/40 bg-plate/15 sm:min-h-96"
                  />
                ))
              : null}
            {bays.map((c) => (
              <li key={c.slug} className="flex last:odd:col-span-2 md:last:odd:col-span-1">
                <Link
                  href={`/${lang}/c/${c.slug}`}
                  className="bay-plate flex min-h-44 w-full flex-col sm:min-h-96 border-b-[6px] border-gold bg-plate p-5 text-white outline-offset-4"
                >
                  <span aria-hidden className="text-7xl font-extrabold leading-none tracking-tight sm:text-8xl">
                    {letters.get(c.slug)}
                  </span>
                  <span className="mt-4 text-lg font-bold leading-tight">{localName(lang, c)}</span>
                  <span lang={other} className="text-sm text-white/75">
                    {localName(other, c)}
                  </span>
                  {byBay.get(c.slug)?.length ? (
                    <span className="mt-4 hidden space-y-2 border-t border-white/20 pt-3 text-xs text-white/85 sm:block">
                      {byBay.get(c.slug)!.map((p) => (
                        <span key={p.slug} className="block">
                          <span className="block truncate">{localName(lang, p)}</span>
                          <span className="block font-semibold tabular-nums text-white">{formatMoney(lang, p.price, p.currency)}</span>
                        </span>
                      ))}
                    </span>
                  ) : null}
                  <span className="mt-auto pt-4 text-xs font-semibold uppercase tracking-wide text-white/75">{productCount(t, c.product_count)}</span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>

      <BuyAgainRow lang={lang} />

      <RecentlyViewed lang={lang} />

      <section aria-labelledby="home-new">
        <h2 id="home-new" className="mb-4 text-xl font-bold text-navy">
          {t("home.newArrivals")}
        </h2>
        {stock.data ? (
          <ProductGrid lang={lang} products={stock.data.results.slice(0, 8)} letters={letters} />
        ) : stock.error ? null : (
          // Blank tags at the grid's size hold the page still while the shelf loads.
          <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4" aria-busy>
            <li className="sr-only">{t("common.loading")}</li>
            {Array.from({ length: 8 }, (_, i) => (
              <li key={i} aria-hidden className="tag-stock h-48 opacity-60 sm:h-44" />
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
