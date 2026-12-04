import { describe, expect, it } from "vitest";

import {
  amountInWords,
  code128,
  netUnitPrice,
  numberInWords,
  totalQuantity,
} from "./receipt";

describe("amount in words", () => {
  it("writes riyals and dirhams like the printed invoice", () => {
    expect(amountInWords("35.50", "QAR")).toBe("Thirty Five QAR and 50/100");
    expect(amountInWords("0.05", "QAR")).toBe("Zero QAR and 05/100");
    expect(amountInWords("1000", "QAR")).toBe("One Thousand QAR and 00/100");
  });

  it("handles hundreds, thousands and millions", () => {
    expect(numberInWords(BigInt(1235))).toBe(
      "One Thousand Two Hundred Thirty Five",
    );
    expect(numberInWords(BigInt(2000019))).toBe("Two Million Nineteen");
    expect(numberInWords(BigInt(110))).toBe("One Hundred Ten");
  });
});

describe("item quantities and prices", () => {
  it("adds decimal quantities exactly", () => {
    expect(totalQuantity(["1.000", "1.000", "2.000"])).toBe("4");
    expect(totalQuantity(["1.5", "0.25"])).toBe("1.75");
    expect(totalQuantity([])).toBe("0");
  });

  it("works out the net unit price after a line discount", () => {
    expect(netUnitPrice("22.00", "1.000")).toBe("22.00");
    expect(netUnitPrice("40.50", "3")).toBe("13.50");
    expect(netUnitPrice("10.00", "3")).toBe("3.33");
  });
});

describe("Code 128 barcode", () => {
  it("matches a reference encoder (ReportLab) symbol for symbol", () => {
    // ReportLab: Code128("SI-Doh-7a") encodes to start B, 8 characters, check 47, stop.
    expect(code128("SI-Doh-7a")?.join("")).toBe(
      "2112142131132313111221321123131341111224111221323121311211241331212331112",
    );
  });

  it("refuses text it cannot encode", () => {
    expect(code128("")).toBeNull();
    expect(code128("فاتورة")).toBeNull();
  });
});
