import { describe, expect, it } from "vitest";

import { formatPrice, formatQuantity, groupDigits, isDecimal } from "./decimal";

describe("groupDigits", () => {
  it("adds thousands separators without touching the decimals", () => {
    expect(groupDigits("20205.20")).toBe("20,205.20");
    expect(groupDigits("1234567")).toBe("1,234,567");
    expect(groupDigits("999.99")).toBe("999.99");
    expect(groupDigits("-1500.00")).toBe("-1,500.00");
    expect(groupDigits("")).toBe("—");
    expect(groupDigits("n/a")).toBe("n/a");
  });
});

describe("formatPrice", () => {
  it("keeps at least two decimal places and drops trailing zeros beyond them", () => {
    expect(formatPrice("35.0000")).toBe("35.00");
    expect(formatPrice("0.1500")).toBe("0.15");
    expect(formatPrice("33.3333")).toBe("33.3333");
    expect(formatPrice("50.4000")).toBe("50.40");
    expect(formatPrice("12")).toBe("12.00");
  });

  it("shows a dash for missing values", () => {
    expect(formatPrice(null)).toBe("—");
    expect(formatPrice("")).toBe("—");
  });
});

describe("formatQuantity", () => {
  it("drops trailing zeros", () => {
    expect(formatQuantity("14.4000")).toBe("14.4");
    expect(formatQuantity("3.0000")).toBe("3");
    expect(formatQuantity("1.440000")).toBe("1.44");
  });
});

describe("isDecimal", () => {
  it("accepts non-negative decimals within the allowed places", () => {
    expect(isDecimal("12.75", 2)).toBe(true);
    expect(isDecimal("12.755", 2)).toBe(false);
    expect(isDecimal("-1")).toBe(false);
    expect(isDecimal("1e3")).toBe(false);
    expect(isDecimal(" 7 ")).toBe(true);
  });
});
