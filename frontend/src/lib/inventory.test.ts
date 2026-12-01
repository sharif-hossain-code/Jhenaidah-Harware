import { describe, expect, it } from "vitest";

import { isSignedDecimal, splitSerials, statusTone } from "./inventory";

describe("inventory helpers", () => {
  it("accepts signed quantities with at most four places, never zero", () => {
    expect(isSignedDecimal("-3")).toBe(true);
    expect(isSignedDecimal("1.44")).toBe(true);
    expect(isSignedDecimal("0")).toBe(false);
    expect(isSignedDecimal("1.23456")).toBe(false);
    expect(isSignedDecimal("abc")).toBe(false);
  });

  it("splits serial numbers on spaces and commas", () => {
    expect(splitSerials(" SN-1, SN-2\nSN-3 ")).toEqual(["SN-1", "SN-2", "SN-3"]);
    expect(splitSerials("")).toEqual([]);
  });

  it("colours statuses", () => {
    expect(statusTone("received")).toBe("success");
    expect(statusTone("mismatch")).toBe("danger");
    expect(statusTone("pending_approval")).toBe("info");
  });
});
