"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";

import { api } from "@/lib/api";
import { localName, productCount, translator, type Lang } from "@/lib/i18n";
import { formatMoney, shopErrorMessage, unitName, type ProductCard, type ProductList, type ShopCategory, type StockLabel } from "@/lib/shop";

import { StoreNotice } from "./shell";

export function StockTag({ lang, stock }: { lang: Lang; stock: StockLabel }) {
  const t = translator(lang);
  const tone =
    stock === "in_stock" ? "bg-success/10 text-success" : stock === "low_stock" ? "bg-gold/20 text-navy" : "bg-danger/10 text-danger";
  return <span className={`inline-block rounded-full px-2 py-0.5 text-xs font-medium ${tone}`}>{t(`stock.${stock}`)}</span>;
}

export function ProductTile({ lang, product }: { lang: Lang; product: ProductCard }) {
  const t = translator(lang);
  const name = localName(lang, product);
  return (
    <li className="flex">
      <Link
        href={`/${lang}/p/${product.slug}`}
        className="flex w-full flex-col overflow-hidden rounded-lg bg-surface shadow-sm transition-shadow hover:shadow-md"
      >
        <div className="flex aspect-[4/3] items-center justify-center bg-background">
          {product.image ? (
            // eslint-disable-next-line @next/next/no-img-element -- product media is served from the backend's storage
            <img src={product.image.url} alt={product.image.alt} className="h-full w-full object-cover" loading="lazy" />
          ) : (
            <span aria-hidden className="text-3xl font-bold text-navy/20">
              {name.slice(0, 1)}
            </span>
          )}
        </div>
        <div className="flex flex-1 flex-col gap-1 p-3">
          {product.brand ? <p className="text-xs text-muted">{product.brand}</p> : null}
          <h3 className="text-sm font-semibold text-foreground">{name}</h3>
          <div className="mt-auto flex flex-wrap items-end justify-between gap-2 pt-2">
            <p className="text-sm">
              {product.price_from ? <span className="text-xs text-muted">{t("price.from")} </span> : null}
              <span className="font-bold text-navy">{formatMoney(lang, product.price, product.currency)}</span>
              <span className="text-xs text-muted"> {t("price.per", { unit: unitName(lang, product.unit) })}</span>
            </p>
            <StockTag lang={lang} stock={product.stock} />
          </div>
        </div>
      </Link>
    </li>
  );
}

export function ProductGrid({ lang, products }: { lang: Lang; products: ProductCard[] }) {
  return (
    <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
      {products.map((p) => (
        <ProductTile key={p.slug} lang={lang} product={p} />
      ))}
    </ul>
  );
}

export function useCategories() {
  return useQuery({ queryKey: ["shop", "categories"], queryFn: () => api<ShopCategory[]>("/shop/categories/"), staleTime: 300_000 });
}

const SORTS = ["relevance", "name", "price_asc", "price_desc", "newest"] as const;

/** Product listing with filters and sorting kept in the address bar, so results can be shared. */
export function ProductBrowser({ lang, category, title }: { lang: Lang; category?: string; title?: string }) {
  const t = translator(lang);
  const router = useRouter();
  const pathname = usePathname();
  const search = useSearchParams();
  const q = search.get("q") ?? "";
  const sort = search.get("sort") ?? (q ? "relevance" : "name");
  const brand = search.get("brand") ?? "";
  const inStock = search.get("in_stock") === "1";
  const page = Math.max(1, Number(search.get("page") ?? "1") || 1);
  const params: Record<string, string | undefined> = {
    category,
    q: q || undefined,
    sort,
    brand: brand || undefined,
    in_stock: inStock ? "true" : undefined,
    page: String(page),
    page_size: "24",
  };
  const list = useQuery({
    queryKey: ["shop", "products", params],
    queryFn: () => api<ProductList>("/shop/products/", { params }),
  });
  const categories = useCategories();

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

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-navy">{heading}</h1>
          {list.data ? <p className="text-sm text-muted">{productCount(t, list.data.count)}</p> : null}
        </div>
        <div className="flex items-center gap-2">
          <label htmlFor="sort" className="text-sm text-muted">
            {t("products.sort")}
          </label>
          <select
            id="sort"
            value={sort}
            onChange={(e) => update({ sort: e.target.value })}
            className="rounded-md border border-border bg-surface px-2 py-1.5 text-sm"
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
                <Link href={`/${lang}/c/${c.slug}`} className="inline-block rounded-full border border-border bg-surface px-3 py-1 text-sm hover:border-blue">
                  {localName(lang, c)} <span className="text-muted">({c.product_count})</span>
                </Link>
              </li>
            ))}
          </ul>
        </nav>
      ) : null}
      <div className="grid grid-cols-[minmax(0,1fr)] gap-4 md:grid-cols-[13rem_minmax(0,1fr)]">
        <aside aria-label={t("filters.title")} className="space-y-4 rounded-lg bg-surface p-4 shadow-sm md:self-start">
          <h2 className="text-sm font-semibold">{t("filters.title")}</h2>
          <div className="space-y-1">
            <label htmlFor="brand" className="block text-sm">
              {t("filters.brand")}
            </label>
            <select
              id="brand"
              value={brand}
              onChange={(e) => update({ brand: e.target.value })}
              className="w-full rounded-md border border-border bg-surface px-2 py-1.5 text-sm"
            >
              <option value="">{t("filters.allBrands")}</option>
              {(list.data?.facets.brands ?? []).map((b) => (
                <option key={b.name} value={b.name}>
                  {b.name} ({b.count})
                </option>
              ))}
            </select>
          </div>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={inStock} onChange={(e) => update({ in_stock: e.target.checked ? "1" : null })} />
            {t("filters.inStock")}
          </label>
          {brand || inStock ? (
            <button type="button" className="text-sm text-blue hover:underline" onClick={() => update({ brand: null, in_stock: null })}>
              {t("filters.clear")}
            </button>
          ) : null}
        </aside>
        <section aria-live="polite" aria-busy={list.isFetching}>
          {list.isPending ? (
            <p className="py-6 text-sm text-muted">{t("common.loading")}</p>
          ) : list.error ? (
            <StoreNotice tone="danger">{shopErrorMessage(t, list.error)}</StoreNotice>
          ) : list.data.results.length === 0 ? (
            <p className="rounded-lg bg-surface p-6 text-sm text-muted">{t("products.none")}</p>
          ) : (
            <>
              <ProductGrid lang={lang} products={list.data.results} />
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

/** Home page: categories and the newest products. */
export function StoreHome({ lang }: { lang: Lang }) {
  const t = translator(lang);
  const categories = useCategories();
  const newest = useQuery({
    queryKey: ["shop", "products", { sort: "newest", page_size: "8" }],
    queryFn: () => api<ProductList>("/shop/products/", { params: { sort: "newest", page_size: "8" } }),
  });
  const top = (categories.data ?? []).filter((c) => c.parent === null);
  return (
    <div className="space-y-8">
      <section className="rounded-xl bg-gradient-to-br from-navy to-blue px-6 py-10 text-white">
        <h1 className="max-w-2xl text-2xl font-bold sm:text-3xl">{t("store.name")}</h1>
        <p className="mt-3 max-w-2xl text-white/85">{t("store.tagline")}</p>
        <Link href={`/${lang}/search`} className="mt-5 inline-block rounded-md bg-gold px-4 py-2 font-semibold text-navy hover:opacity-90">
          {t("home.viewAll")}
        </Link>
      </section>
      <section aria-labelledby="home-categories">
        <h2 id="home-categories" className="mb-3 text-lg font-semibold">
          {t("home.shopByCategory")}
        </h2>
        {categories.error ? (
          <StoreNotice tone="danger">{shopErrorMessage(t, categories.error)}</StoreNotice>
        ) : (
          <ul className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            {top.map((c) => (
              <li key={c.slug}>
                <Link
                  href={`/${lang}/c/${c.slug}`}
                  className="block rounded-lg bg-surface p-4 font-medium text-navy shadow-sm hover:shadow-md"
                >
                  {localName(lang, c)}
                  <span className="block text-xs font-normal text-muted">{productCount(t, c.product_count)}</span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>
      <section aria-labelledby="home-new">
        <h2 id="home-new" className="mb-3 text-lg font-semibold">
          {t("home.newArrivals")}
        </h2>
        {newest.data ? <ProductGrid lang={lang} products={newest.data.results} /> : newest.error ? null : <p className="text-sm text-muted">{t("common.loading")}</p>}
      </section>
    </div>
  );
}
