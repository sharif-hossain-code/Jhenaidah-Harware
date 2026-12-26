import { describe, expect, it } from "vitest";

import { contentSecurityPolicy, securityHeaders } from "./security-headers";

describe("security headers", () => {
  it("forbid framing and sniffing everywhere", () => {
    const names = securityHeaders(false).map((h) => h.key);
    expect(names).toContain("X-Frame-Options");
    expect(names).toContain("X-Content-Type-Options");
    expect(names).not.toContain("Content-Security-Policy");
  });

  it("add a content security policy in production", () => {
    const csp = securityHeaders(true).find(
      (h) => h.key === "Content-Security-Policy",
    );
    expect(csp?.value).toBe(contentSecurityPolicy());
    expect(csp?.value).toContain("frame-ancestors 'none'");
    expect(csp?.value).toContain("object-src 'none'");
    expect(csp?.value).not.toContain("unsafe-eval");
  });

  it("let product images load from https links, but nothing else", () => {
    const rules = contentSecurityPolicy().split("; ");
    expect(rules).toContain("img-src 'self' data: blob: https:");
    expect(rules.filter((r) => r.includes("https:"))).toHaveLength(1);
  });
});
