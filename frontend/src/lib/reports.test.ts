import { describe, expect, it } from "vitest";

import { isNumeric, reportParams, tileText } from "./reports";

describe("reports", () => {
  it("sends only the filters a report understands", () => {
    expect(
      reportParams(
        { date_from: "2026-12-01", branch: "b1", warehouse: "", days: "90" },
        ["date_from", "date_to", "branch"],
      ),
    ).toEqual({ date_from: "2026-12-01", branch: "b1" });
  });

  it("formats tiles by kind", () => {
    expect(tileText({ kind: "money", value: "1234.5" })).toBe("1234.50");
    expect(tileText({ kind: "percent", value: "31.4" })).toBe("31.4 %");
    expect(tileText({ kind: "count", value: 3 })).toBe("3");
    expect(tileText({ kind: "percent", value: "" })).toBe("—");
  });

  it("spots numeric cells", () => {
    expect(isNumeric("12.50")).toBe(true);
    expect(isNumeric("-3")).toBe(true);
    expect(isNumeric(4)).toBe(true);
    expect(isNumeric("CEM-OPC-50")).toBe(false);
    expect(isNumeric("2026-12-02")).toBe(false);
  });
});
