import type { NextConfig } from "next";

import { securityHeaders } from "./src/lib/security-headers";

const nextConfig: NextConfig = {
  // Self-contained server bundle for the Docker image (see Dockerfile).
  output: "standalone",
  async headers() {
    return [
      {
        source: "/:path*",
        headers: securityHeaders(process.env.NODE_ENV === "production"),
      },
    ];
  },
  cacheComponents: true,
  partialPrefetching: true,
  poweredByHeader: false,
  experimental: {
    // ERP pages are client-rendered behind the sign-in check (ErpShell), so the
    // framework's implicit instant-navigation validation reports every page as
    // "dropped" in development. Validate only segments that opt in with `instant`.
    instantInsights: { validationLevel: "manual-warning" },
  },
  // Django URLs end in "/". Keep them intact for the /api proxy route.
  skipTrailingSlashRedirect: true,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
