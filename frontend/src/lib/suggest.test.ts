import { describe, expect, it } from "vitest";

import { highlight, matchCategories, matchRank, normalize, readRecent, withRecent, writeRecent } from "./suggest";

describe("normalize", () => {
  it("folds case, spacing and Arabic letter variants", () => {
    expect(normalize("  Portland   CEMENT ")).toBe("portland cement");
    expect(normalize("إسمنت")).toBe(normalize("اسمنت"));
    expect(normalize("مُسَمَّار")).toBe("مسمار");
  });
});

describe("matchRank", () => {
  it("prefers a match at the start, then at a word start", () => {
    expect(matchRank("Cement & concrete", "cem")).toBe(3);
    expect(matchRank("White cement", "cem")).toBe(2);
    expect(matchRank("Precement", "cem")).toBe(1);
    expect(matchRank("Timber", "cem")).toBe(0);
    expect(matchRank("Timber", " ")).toBe(0);
  });
});

describe("matchCategories", () => {
  const cats = [
    { slug: "paint", name: "Paint", name_ar: "دهانات", product_count: 4 },
    { slug: "cement", name: "Cement & concrete", name_ar: "إسمنت وخرسانة", product_count: 9 },
    { slug: "white", name: "White cement", name_ar: "إسمنت أبيض", product_count: 2 },
  ];
  it("ranks by match quality and needs two characters", () => {
    expect(matchCategories(cats, "c")).toEqual([]);
    expect(matchCategories(cats, "cem").map((c) => c.slug)).toEqual(["cement", "white"]);
  });
  it("matches Arabic names, ignoring hamza on alef", () => {
    expect(matchCategories(cats, "اسمنت").map((c) => c.slug)).toEqual(["cement", "white"]);
  });
  it("respects the limit", () => {
    expect(matchCategories(cats, "cem", 1)).toHaveLength(1);
  });
});

describe("highlight", () => {
  it("splits around the typed text, keeping the label's spelling", () => {
    expect(highlight("Portland Cement 50 kg", "cement")).toEqual([
      { text: "Portland ", match: false },
      { text: "Cement", match: true },
      { text: " 50 kg", match: false },
    ]);
    expect(highlight("Timber", "cem")).toEqual([{ text: "Timber", match: false }]);
    expect(highlight("Timber", "")).toEqual([{ text: "Timber", match: false }]);
  });
});

describe("recent searches", () => {
  it("moves a term to the front without case duplicates and caps the list", () => {
    expect(withRecent(["tiles", "Cement"], "cement ")).toEqual(["cement", "tiles"]);
    expect(withRecent(["a", "b", "c", "d", "e"], "f")).toEqual(["f", "a", "b", "c", "d"]);
    expect(withRecent(["a"], "   ")).toEqual(["a"]);
  });
  it("reads and writes through storage and survives bad data", () => {
    const store = new Map<string, string>();
    const storage = {
      getItem: (k: string) => store.get(k) ?? null,
      setItem: (k: string, v: string) => void store.set(k, v),
      removeItem: (k: string) => void store.delete(k),
    };
    writeRecent(["cement"], storage);
    expect(readRecent(storage)).toEqual(["cement"]);
    store.set("jh.recent-searches", "{not json");
    expect(readRecent(storage)).toEqual([]);
    store.set("jh.recent-searches", JSON.stringify([1, "pipe"]));
    expect(readRecent(storage)).toEqual(["pipe"]);
    writeRecent([], storage);
    expect(store.size).toBe(0);
  });
});
