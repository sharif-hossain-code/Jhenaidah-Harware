import { afterEach, describe, expect, it, vi } from "vitest";

import { api, ApiError } from "./api";

afterEach(() => {
  vi.unstubAllGlobals();
  document.cookie = "csrftoken=; expires=Thu, 01 Jan 1970 00:00:00 GMT";
});

describe("api", () => {
  it("sends the CSRF token on unsafe requests", async () => {
    document.cookie = "csrftoken=abc123";
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ ok: true }), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    await api("/branches/", { method: "POST", body: { code: "A" } });
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/v1/branches/");
    expect(init.headers["X-CSRFToken"]).toBe("abc123");
    expect(init.body).toBe('{"code":"A"}');
  });

  it("sends FormData as multipart without a JSON content type", async () => {
    document.cookie = "csrftoken=abc123";
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ ok: true }), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    const form = new FormData();
    form.append("dry_run", "true");
    await api("/products/import/", { method: "POST", body: form });
    const [, init] = fetchMock.mock.calls[0];
    expect(init.body).toBe(form);
    expect(init.headers["Content-Type"]).toBeUndefined();
    expect(init.headers["X-CSRFToken"]).toBe("abc123");
  });

  it("turns the backend error format into an ApiError", async () => {
    const body = {
      error: { code: "invalid", message: "Request validation failed.", details: { code: ["Taken."] } },
    };
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status: 400 })));
    const error = await api("/branches/").catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).fieldErrors()).toEqual({ code: "Taken." });
    expect((error as ApiError).describe()).toBe("code: Taken.");
  });

  it("drops empty query parameters", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response("{}", { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    await api("/users/", { params: { search: "", page: "2" } });
    expect(fetchMock.mock.calls[0][0]).toBe("/api/v1/users/?page=2");
  });
});
