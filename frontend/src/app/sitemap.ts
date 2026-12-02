import type { MetadataRoute } from "next";
import { connection } from "next/server";

import { LANGS } from "@/lib/i18n";
import { getSitemap, siteUrl } from "@/lib/shop-server";

/** Store pages in both languages, built from the live catalogue on each request. */
export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  await connection();
  const base = siteUrl();
  const data = await getSitemap().catch(() => null);
  const alternates = (path: string) => ({ languages: Object.fromEntries(LANGS.map((l) => [l, `${base}/${l}${path}`])) });
  const pages: MetadataRoute.Sitemap = LANGS.map((lang) => ({
    url: `${base}/${lang}`,
    changeFrequency: "daily",
    priority: 1,
    alternates: alternates(""),
  }));
  for (const lang of LANGS) {
    for (const slug of data?.categories ?? []) {
      pages.push({ url: `${base}/${lang}/c/${slug}`, changeFrequency: "daily", priority: 0.7, alternates: alternates(`/c/${slug}`) });
    }
    for (const p of data?.products ?? []) {
      pages.push({
        url: `${base}/${lang}/p/${p.slug}`,
        lastModified: p.updated_at,
        changeFrequency: "weekly",
        priority: 0.8,
        alternates: alternates(`/p/${p.slug}`),
      });
    }
  }
  return pages;
}
