import { describe, expect, it } from "vitest";

import { checkAllocations, checkDraft, formatAmount, fromUnits, monthStart, sourceLabel, toUnits } from "./accounting";

const blank = { description: "", branch: "" };

describe("amounts", () => {
  it("converts exactly, without floating point", () => {
    expect(toUnits("0.1") + toUnits("0.2")).toBe(toUnits("0.3"));
    expect(fromUnits(toUnits("12.3456"), 4)).toBe("12.3456");
    expect(fromUnits(toUnits("-7.5"))).toBe("-7.50");
  });

  it("formats for reports, negatives in brackets", () => {
    expect(formatAmount("1234567.8949")).toBe("1,234,567.89");
    expect(formatAmount("0.005")).toBe("0.01");
    expect(formatAmount("-30.3333")).toBe("(30.33)");
    expect(formatAmount("-30.3333", { brackets: false })).toBe("-30.33");
    expect(formatAmount("-0.0001")).toBe("0.00");
    expect(formatAmount(null)).toBe("—");
  });
});

describe("checkDraft", () => {
  it("accepts a balanced journal", () => {
    const check = checkDraft([
      { account: "a", debit: "600", credit: "", ...blank },
      { account: "b", debit: "", credit: "600.00", ...blank },
      { account: "", debit: "", credit: "", ...blank },
    ]);
    expect(check).toMatchObject({ balanced: true, problems: [], difference: "0.0000" });
  });

  it("reports what is wrong", () => {
    const check = checkDraft([
      { account: "a", debit: "10", credit: "5", ...blank },
      { account: "", debit: "", credit: "4.99", ...blank },
    ]);
    expect(check.balanced).toBe(false);
    expect(check.problems).toEqual([
      "Line 1: enter either a debit or a credit.",
      "Line 2: choose an account.",
      "Debits and credits must be equal.",
    ]);
    expect(checkDraft([{ account: "a", debit: "1", credit: "", ...blank }]).problems).toContain(
      "A journal needs at least two lines.",
    );
  });
});

describe("checkAllocations", () => {
  it("keeps allocations within the payment and each balance", () => {
    expect(checkAllocations("500", [{ reference: "SINV-1", amount: "400", balance: "876.00" }])).toEqual([]);
    expect(checkAllocations("500", [{ reference: "SINV-1", amount: "900", balance: "876.00" }])).toEqual([
      "SINV-1: only 876.00 is left to settle.",
      "Allocations add up to more than the payment.",
    ]);
  });
});

describe("helpers", () => {
  it("labels sources and months", () => {
    expect(sourceLabel("pos_sale")).toBe("Till sale");
    expect(sourceLabel("")).toBe("Manual");
    expect(monthStart("2026-12-17")).toBe("2026-12-01");
  });
});
