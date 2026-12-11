import { describe, expect, it } from "vitest";

import { cartWithAll, linesToText, parseQuickOrder, westernDigits } from "./quick-order";
import type { Cart } from "./shop";

describe("parseQuickOrder", () => {
  it("reads code, quantity and unit separated by spaces, tabs, commas or semicolons", () => {
    expect(parseQuickOrder("CEM-OPC-50 10\nTILE-6060-BG\t4\tbox\nPNT-EMU-WHT, 2\nSCR-4X40;5")).toEqual([
      { code: "CEM-OPC-50", quantity: "10" },
      { code: "TILE-6060-BG", quantity: "4", unit: "box" },
      { code: "PNT-EMU-WHT", quantity: "2" },
      { code: "SCR-4X40", quantity: "5" },
    ]);
  });

  it("skips blank lines and defaults the quantity to 1", () => {
    expect(parseQuickOrder("\n  CEM-OPC-50  \r\n\n")).toEqual([{ code: "CEM-OPC-50", quantity: "1" }]);
  });

  it("reads Arabic digits as Western digits", () => {
    expect(westernDigits("١٢٫٥ ۳")).toBe("12.5 3");
    expect(parseQuickOrder("6291234500017 ٣")).toEqual([{ code: "6291234500017", quantity: "3" }]);
  });

  it("writes lines back as text for fixing", () => {
    expect(linesToText([{ code: "A", quantity: "0" }, { code: "B", quantity: "2", unit: "box" }])).toBe("A 0\nB 2 box");
  });
});

describe("cartWithAll", () => {
  it("keeps the cart and appends the new lines", () => {
    const cart = { lines: [{ variant: "v1", unit: null, quantity: "2" }] } as unknown as Cart;
    expect(cartWithAll(cart, [{ variant: "v2", unit: "u", quantity: "1" }])).toEqual([
      { variant: "v1", unit: null, quantity: "2" },
      { variant: "v2", unit: "u", quantity: "1" },
    ]);
    expect(cartWithAll(undefined, [])).toEqual([]);
  });
});
