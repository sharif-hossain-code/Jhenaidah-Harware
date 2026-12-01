import type { MetadataRoute } from "next";

import { siteUrl } from "@/lib/shop-server";

const PRIVATE = ["/erp", "/pos", "/api/", "/login", "/reset-password", "/status", "/sandbox-pay"];
const STORE_PRIVATE = ["cart", "checkout", "account", "orders", "search", "track"];

export default function robots(): MetadataRoute.Robots {
  return {
    rules: {
      userAgent: "*",
      allow: "/",
      disallow: [...PRIVATE, ...STORE_PRIVATE.flatMap((p) => [`/en/${p}`, `/ar/${p}`])],
    },
    sitemap: `${siteUrl()}/sitemap.xml`,
  };
}
