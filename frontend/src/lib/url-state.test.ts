import { describe, expect, it } from "vitest";

import { nextQuery } from "./url-state";

describe("nextQuery", () => {
  it("sets a value and keeps the other keys", () => {
    expect(nextQuery("q=cement", "status", "posted", "")).toBe("q=cement&status=posted");
  });

  it("leaves the default out of the URL", () => {
    expect(nextQuery("status=open&page=3", "status", "open", "open")).toBe("page=3");
    expect(nextQuery("page=3", "page", "1", "1")).toBe("");
    expect(nextQuery("q=cement", "q", "", "")).toBe("");
  });

  it('keeps "All" when the default is a filter, so it reads back as All', () => {
    const qs = nextQuery("", "status", "", "active");
    expect(qs).toBe("status=");
    expect(new URLSearchParams(qs).get("status") ?? "active").toBe("");
  });

  it("replaces an existing value", () => {
    expect(nextQuery("status=open&q=a", "status", "closed", "open")).toBe("status=closed&q=a");
  });
});
