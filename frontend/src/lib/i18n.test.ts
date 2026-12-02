import { describe, expect, it } from "vitest";

import { dirOf, formatStoreDate, isLang, localName, MESSAGES, switchLangPath, translator } from "./i18n";

describe("storefront translations", () => {
  it("has every key in both languages, with the same placeholders", () => {
    const en = MESSAGES.en;
    const ar = MESSAGES.ar;
    expect(Object.keys(ar).sort()).toEqual(Object.keys(en).sort());
    for (const key of Object.keys(en) as (keyof typeof en)[]) {
      expect(ar[key].trim(), key).not.toBe("");
      const vars = (text: string) => (text.match(/\{\w+\}/g) ?? []).sort();
      expect(vars(ar[key]), key).toEqual(vars(en[key]));
    }
  });

  it("fills placeholders and leaves unknown ones alone", () => {
    expect(translator("en")("products.count", { count: 3 })).toBe("3 products");
    expect(translator("ar")("products.count", { count: 3 })).toBe("3 منتج");
    expect(translator("en")("search.resultsFor", {})).toBe("Results for “{q}”");
  });

  it("knows the languages and their direction", () => {
    expect(isLang("ar")).toBe(true);
    expect(isLang("fr")).toBe(false);
    expect(isLang(undefined)).toBe(false);
    expect(dirOf("ar")).toBe("rtl");
    expect(dirOf("en")).toBe("ltr");
  });

  it("switches the language of a store path", () => {
    expect(switchLangPath("/en/p/cement", "ar")).toBe("/ar/p/cement");
    expect(switchLangPath("/ar", "en")).toBe("/en");
    expect(switchLangPath("/english-page", "ar")).toBe("/ar/english-page");
  });

  it("uses the Arabic name when there is one", () => {
    expect(localName("ar", { name: "Cement", name_ar: "إسمنت" })).toBe("إسمنت");
    expect(localName("ar", { name: "Cement", name_ar: "" })).toBe("Cement");
    expect(localName("en", { name: "Cement", name_ar: "إسمنت" })).toBe("Cement");
  });

  it("writes dates in Qatar time", () => {
    expect(formatStoreDate("en", "2026-12-01T21:30:00Z")).toContain("00:30");
    expect(formatStoreDate("en", null)).toBe("—");
  });
});
