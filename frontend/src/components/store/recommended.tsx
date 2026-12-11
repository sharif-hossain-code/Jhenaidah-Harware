"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api";
import { translator, type Lang } from "@/lib/i18n";
import type { Recommendations } from "@/lib/shop";

import { ProductGrid, useYard } from "./products";

/**
 * Recommended products: "Often bought together" (from the store's paid orders and till
 * sales) and "You may also like" (same category, sibling categories, same brand). The
 * server picks them and prices them; each row hides itself when it is empty.
 *
 * Give `product` on a product page, or `products` (slugs) for the cart.
 */
export function Recommended({ lang, product, products }: { lang: Lang; product?: string; products?: string[] }) {
  const t = translator(lang);
  const { letters } = useYard();
  const slugs = [...(products ?? [])].sort();
  const path = product
    ? `/shop/products/${encodeURIComponent(product)}/recommendations/`
    : `/shop/recommendations/?products=${slugs.map(encodeURIComponent).join(",")}`;
  const recs = useQuery({
    queryKey: ["shop", "recommendations", product ?? slugs.join(",")],
    queryFn: () => api<Recommendations>(path),
    enabled: Boolean(product) || slugs.length > 0,
    staleTime: 60_000,
    placeholderData: keepPreviousData,
  });
  if (!recs.data) return null;
  const rows = [
    { id: "bought-together", title: t("recommend.together"), items: recs.data.bought_together },
    { id: "similar", title: t(product ? "recommend.similar" : "recommend.cart"), items: recs.data.similar },
  ].filter((r) => r.items.length > 0);
  if (rows.length === 0) return null;
  return (
    <div className="space-y-6" data-testid="recommended">
      {rows.map((r) => (
        <section key={r.id} aria-labelledby={`rec-${r.id}`} className="space-y-3">
          <h2 id={`rec-${r.id}`} className="text-lg font-bold text-navy">
            {r.title}
          </h2>
          <ProductGrid lang={lang} products={r.items} letters={letters} />
        </section>
      ))}
    </div>
  );
}
