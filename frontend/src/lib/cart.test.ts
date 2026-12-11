import { describe, expect, it } from "vitest";

import { addScanned, findRepeat, lineBody, lineProblem, lineWarning, newLine, stepQuantity } from "./cart";

const base = { variant: "v1", sku: "CEM", name: "Cement", tracking: "none", units: [{ id: "u1", code: "bag", factor: "1" }], unit: "u1" };

describe("cart", () => {
  it("adds one more on a repeat scan of the same item and unit", () => {
    let lines = addScanned([], newLine(base));
    lines = addScanned(lines, newLine(base));
    expect(lines).toHaveLength(1);
    expect(lines[0].quantity).toBe("2");
    lines = addScanned(lines, newLine({ ...base, unit: "u2" }));
    expect(lines).toHaveLength(2);
  });

  it("keeps serial items on their own lines", () => {
    const serial = { ...base, tracking: "serial" };
    expect(addScanned(addScanned([], newLine(serial)), newLine(serial))).toHaveLength(2);
  });

  it("steps whole quantities and leaves decimals alone", () => {
    expect(stepQuantity("2", 1)).toBe("3");
    expect(stepQuantity("1", -1)).toBe("1");
    expect(stepQuantity("1.44", 1)).toBe("1.44");
  });

  it("validates quantity and discount", () => {
    expect(lineProblem(newLine({ ...base, quantity: "0" }))).toMatch(/quantity/);
    expect(lineProblem(newLine({ ...base, quantity: "1.23456" }))).toMatch(/quantity/);
    expect(lineProblem(newLine({ ...base, discount: "120" }))).toMatch(/Discount/);
    expect(lineProblem(newLine({ ...base, quantity: "2.5", discount: "10" }))).toBeNull();
  });

  it("finds the line a repeat scan adds to", () => {
    const first = newLine(base);
    expect(findRepeat([first], newLine(base))).toBe(first);
    expect(findRepeat([first], newLine({ ...base, unit: "u2" }))).toBeUndefined();
    expect(findRepeat([{ ...first, quantity: "1.5" }], newLine(base))).toBeUndefined();
  });

  it("warns about large quantities without blocking them", () => {
    expect(lineWarning(newLine({ ...base, quantity: "999" }))).toBeNull();
    expect(lineWarning(newLine({ ...base, quantity: "6291" }))).toMatch(/Large quantity/);
    expect(lineProblem(newLine({ ...base, quantity: "6291" }))).toBeNull();
    // An invalid line shows its problem, not a warning.
    expect(lineWarning(newLine({ ...base, quantity: "0" }))).toBeNull();
  });

  it("builds the API body", () => {
    expect(lineBody(newLine({ ...base, quantity: "3", discount: "10" }))).toEqual({ variant: "v1", unit: "u1", quantity: "3", discount_percent: "10" });
    expect(lineBody(newLine({ ...base, tracking: "serial", serials: "a1, b2 c3" })).serials).toEqual(["a1", "b2", "c3"]);
    expect(lineBody(newLine({ ...base, discount: "0" }))).not.toHaveProperty("discount_percent");
  });
});
