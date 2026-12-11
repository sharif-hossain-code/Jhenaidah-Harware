import { describe, expect, it } from "vitest";

import { parseViewed, withViewed, type Viewed } from "./recently-viewed";

const item = (slug: string): Viewed => ({ slug, name: slug, name_ar: "", image: null });

describe("withViewed", () => {
  it("puts the latest first without duplicates", () => {
    expect(withViewed([item("a"), item("b")], item("b")).map((v) => v.slug)).toEqual(["b", "a"]);
  });

  it("keeps a limited number", () => {
    const many = Array.from({ length: 10 }, (_, i) => item(String(i)));
    expect(withViewed(many, item("new"), 8)).toHaveLength(8);
  });
});

describe("parseViewed", () => {
  it("survives missing or broken storage", () => {
    expect(parseViewed(null)).toEqual([]);
    expect(parseViewed("{not json")).toEqual([]);
    expect(parseViewed('{"slug":"a"}')).toEqual([]);
  });

  it("drops malformed entries and never keeps extra fields such as a price", () => {
    const raw = JSON.stringify([{ slug: "a", name: "A", price: "1.00" }, { name: "no slug" }, 42]);
    expect(parseViewed(raw)).toEqual([{ slug: "a", name: "A", name_ar: "", image: null }]);
  });
});
