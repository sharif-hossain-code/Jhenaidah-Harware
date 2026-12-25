/**
 * Server-side reads of the public catalogue, for pages that search engines index
 * (product and category pages, the sitemap). Only public endpoints are called and no
 * cookies are forwarded, so these show retail prices and stock labels only.
 */
import { cache } from "react";

import { getServerApiBaseUrl } from "./config";
import type { ProductDetail, ShopCategory } from "./shop";

async function shopGet<T>(path: string): Promise<T | null> {
  const response = await fetch(`${getServerApiBaseUrl()}/api/v1/shop${path}`, {
    // Django redirects plain HTTP to HTTPS in production. This call stays inside the private
    // network, so it says so the way the proxy does.
    headers: { Accept: "application/json", "X-Forwarded-Proto": "https" },
    cache: "no-store",
  });
  if (response.status === 404 || response.status === 503) return null;
  if (!response.ok) throw new Error(`Store API ${path} failed (HTTP ${response.status}).`);
  return (await response.json()) as T;
}

export const getProduct = cache((slug: string) => shopGet<ProductDetail>(`/products/${encodeURIComponent(slug)}/`));

export const getCategories = cache(() => shopGet<ShopCategory[]>("/categories/"));

export type SitemapData = { products: { slug: string; updated_at: string }[]; categories: string[] };

export const getSitemap = cache(() => shopGet<SitemapData>("/sitemap/"));

/** The public site address used in canonical links and the sitemap. */
export function siteUrl(): string {
  return (process.env.SITE_URL ?? process.env.FRONTEND_URL ?? "http://localhost:3000").replace(/\/+$/, "");
}
