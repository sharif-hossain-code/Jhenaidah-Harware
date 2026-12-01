import { describe, expect, it } from "vitest";

import { ApiError } from "./api";
import { translator } from "./i18n";
import { cartWith, cartWithUnit, formatMoney, quantityStep, shopErrorMessage, type Cart } from "./shop";

function cart(lines: { variant: string; unit: string | null; quantity: string }[]): Cart {
  return {
    lines: lines.map((l) => ({
      ...l,
      sku: null,
      slug: null,
      name: null,
      name_ar: null,
      image: null,
      unit_info: null,
      units: [],
      unit_price: "1.00",
      line_total: "1.00",
      stock: "in_stock",
      problem: "",
    })),
    subtotal: "0.00",
    delivery_fee: null,
    free_delivery_over: null,
    total: null,
    currency: "QAR",
    weight_kg: "0.000",
    problems: [],
    item_count: lines.length,
    signed_in: false,
  };
}

describe("cart changes sent to the server", () => {
  const current = cart([
    { variant: "a", unit: "bag", quantity: "2" },
    { variant: "b", unit: null, quantity: "1" },
  ]);

  it("sends only item, unit and quantity, never a price", () => {
    const lines = cartWith(current, { variant: "c", unit: null, quantity: "1" }, "add");
    expect(lines).toEqual([
      { variant: "a", unit: "bag", quantity: "2" },
      { variant: "b", unit: null, quantity: "1" },
      { variant: "c", unit: null, quantity: "1" },
    ]);
    expect(JSON.stringify(lines)).not.toContain("price");
  });

  it("sets and removes a line", () => {
    expect(cartWith(current, { variant: "a", unit: "bag", quantity: "5" }, "set")[0].quantity).toBe("5");
    expect(cartWith(current, { variant: "a", unit: "bag", quantity: "0" }, "set")).toEqual([{ variant: "b", unit: null, quantity: "1" }]);
    expect(cartWith(undefined, { variant: "x", unit: null, quantity: "1" }, "set")).toHaveLength(1);
  });

  it("moves a line to another unit", () => {
    expect(cartWithUnit(current, "a", "bag", "tonne")[0]).toEqual({ variant: "a", unit: "tonne", quantity: "2" });
  });
});

describe("display helpers", () => {
  it("formats money for each language", () => {
    expect(formatMoney("en", "18.5000", "QAR")).toBe("QAR 18.50");
    expect(formatMoney("ar", "18.5000", "QAR")).toBe("18.50 ر.ق");
    expect(formatMoney("en", null)).toBe("—");
  });

  it("steps quantities by the unit's decimal places", () => {
    expect(quantityStep(0)).toBe("1");
    expect(quantityStep(2)).toBe("0.01");
  });

  it("translates known API errors and keeps the server's text otherwise", () => {
    const t = translator("ar");
    const known = new ApiError(409, { code: "price_changed", message: "Prices changed.", details: null });
    expect(shopErrorMessage(t, known)).toBe(t("error.price_changed"));
    const other = new ApiError(409, { code: "something_new", message: "Server says no.", details: null });
    expect(shopErrorMessage(t, other)).toBe("Server says no.");
    expect(shopErrorMessage(t, new Error("x"))).toBe(t("common.error"));
  });
});
