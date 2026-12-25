import type { MetadataRoute } from "next";
import { connection } from "next/server";

import { siteUrl } from "@/lib/shop-server";

const PRIVATE = ["/erp", "/pos", "/api/", "/login", "/reset-password", "/status", "/sandbox-pay"];
const STORE_PRIVATE = ["cart", "checkout", "account", "orders", "search", "track"];

/** Built on request: the site address is known when the server runs, not when it is built. */
export default async function robots(): Promise<MetadataRoute.Robots> {
  await connection();
  return {
    rules: {
      userAgent: "*",
      allow: "/",
      disallow: [...PRIVATE, ...STORE_PRIVATE.flatMap((p) => [`/en/${p}`, `/ar/${p}`])],
    },
    sitemap: `${siteUrl()}/sitemap.xml`,
  };
}
