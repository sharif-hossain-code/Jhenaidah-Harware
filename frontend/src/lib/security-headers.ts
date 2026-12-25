/**
 * Security headers for every page (docs/operations/SECURITY_REVIEW.md).
 *
 * The content security policy applies in production builds only: the development
 * server needs `eval` for fast refresh. Next.js adds small inline scripts to each page,
 * so scripts allow 'unsafe-inline' from this site only; no other site may run scripts,
 * receive form posts or frame the app. Images may come from any https address, because
 * product images are stored as https links.
 */
export function contentSecurityPolicy(): string {
  return [
    "default-src 'self'",
    "script-src 'self' 'unsafe-inline'",
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob: https:",
    "font-src 'self' data:",
    "connect-src 'self'",
    "frame-ancestors 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "object-src 'none'",
  ].join("; ");
}

export function securityHeaders(
  production: boolean,
): { key: string; value: string }[] {
  const headers = [
    { key: "X-Content-Type-Options", value: "nosniff" },
    { key: "X-Frame-Options", value: "DENY" },
    { key: "Referrer-Policy", value: "same-origin" },
    {
      key: "Permissions-Policy",
      // The camera stays available to this site for a future barcode scanner.
      value: "camera=(self), microphone=(), geolocation=(), payment=()",
    },
    { key: "Cross-Origin-Opener-Policy", value: "same-origin" },
  ];
  if (production) {
    headers.push({
      key: "Content-Security-Policy",
      value: contentSecurityPolicy(),
    });
  }
  return headers;
}
