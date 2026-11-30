import { afterEach, describe, expect, it, vi } from "vitest";

import { fetchReadiness, interpretReadiness } from "./health";

const healthy = {
  status: "ok",
  service: "jhenaidah-api",
  checks: { database: { status: "ok", latency_ms: 2 }, redis: { status: "ok", latency_ms: 1 } },
  time_zone: "Asia/Qatar",
  currency: "QAR",
};

describe("interpretReadiness", () => {
  it("reports ok for a 200 healthy payload", () => {
    const result = interpretReadiness(200, healthy, "rid-123");
    expect(result).toMatchObject({ kind: "ok", httpStatus: 200, requestId: "rid-123" });
  });

  it("reports degraded for a 503 payload", () => {
    const body = { ...healthy, status: "degraded" };
    expect(interpretReadiness(503, body, null).kind).toBe("degraded");
  });

  it("treats an unexpected body as unreachable", () => {
    expect(interpretReadiness(502, "<html>Bad gateway</html>", null)).toEqual({
      kind: "unreachable",
      error: "Unexpected response from API (HTTP 502).",
    });
  });
});

describe("fetchReadiness", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("returns unreachable when the network call fails", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("fetch failed")));
    const result = await fetchReadiness("http://api.invalid");
    expect(result).toEqual({ kind: "unreachable", error: "API could not be reached (TypeError)." });
  });

  it("calls the readiness endpoint without caching", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify(healthy), { status: 200, headers: { "X-Request-ID": "abc" } }),
    );
    vi.stubGlobal("fetch", fetchMock);
    const result = await fetchReadiness("http://backend:8000");
    expect(fetchMock).toHaveBeenCalledWith(
      "http://backend:8000/api/v1/health/ready/",
      expect.objectContaining({ cache: "no-store" }),
    );
    expect(result).toMatchObject({ kind: "ok", requestId: "abc" });
  });
});
