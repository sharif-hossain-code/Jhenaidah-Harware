import { describe, expect, it } from "vitest";

import { cashSuggestions, fromCents, isMoney, sumMoney, toCents } from "./money";

describe("money", () => {
  it("parses amounts exactly", () => {
    expect(toCents("0.1")).toBe(BigInt(10));
    expect(toCents("156.30")).toBe(BigInt(15630));
    expect(toCents("7")).toBe(BigInt(700));
    expect(() => toCents("1.005")).toThrow();
    expect(() => toCents("-1")).toThrow();
  });

  it("adds without floating-point error", () => {
    expect(fromCents(sumMoney(["0.10", "0.20"]))).toBe("0.30");
    expect(fromCents(toCents("200.00") - toCents("156.30"))).toBe("43.70");
    expect(fromCents(BigInt(-5))).toBe("-0.05");
  });

  it("suggests the exact amount and the next round sums", () => {
    expect(cashSuggestions(toCents("37.50"))).toEqual(["37.50", "40.00", "50.00", "100.00"]);
    expect(cashSuggestions(toCents("40.00"))).toEqual(["40.00", "50.00", "100.00", "200.00"]);
    expect(cashSuggestions(toCents("3.20"))).toEqual(["3.20", "5.00", "10.00", "50.00"]);
    expect(cashSuggestions(toCents("1234.56"))).toEqual(["1234.56", "1240.00", "1250.00", "1300.00"]);
    expect(cashSuggestions(BigInt(0))).toEqual([]);
  });

  it("validates input", () => {
    expect(isMoney("12.50")).toBe(true);
    expect(isMoney("12.505")).toBe(false);
    expect(isMoney("abc")).toBe(false);
  });
});
