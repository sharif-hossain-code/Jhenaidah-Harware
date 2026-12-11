import { describe, expect, it } from "vitest";

import { bayLetter, bayLetters, gaugeLevel, loadLine, topLevel } from "./yard";

describe("bayLetter", () => {
  it("skips I and O and continues past Z", () => {
    expect([0, 1, 7, 8].map(bayLetter)).toEqual(["A", "B", "H", "J"]);
    expect(bayLetter(23)).toBe("Z");
    expect(bayLetter(24)).toBe("AA");
    expect(bayLetter(25)).toBe("AB");
  });
});

describe("bayLetters", () => {
  const cats = [
    { slug: "building", parent: null },
    { slug: "cement", parent: "building" },
    { slug: "electrical", parent: null },
    { slug: "white-cement", parent: "cement" },
    { slug: "orphan", parent: "missing" },
  ];
  it("letters top-level bays in order and gives sub-categories their bay's letter", () => {
    const letters = bayLetters(cats);
    expect(letters.get("building")).toBe("A");
    expect(letters.get("cement")).toBe("A");
    expect(letters.get("white-cement")).toBe("A");
    expect(letters.get("electrical")).toBe("B");
    expect(letters.get("orphan")).toBe("C");
  });
  it("does not loop on a parent cycle", () => {
    const top = topLevel([
      { slug: "a", parent: "b" },
      { slug: "b", parent: "a" },
    ]);
    expect(top.size).toBe(2);
  });
});

describe("gaugeLevel", () => {
  it("reads full, low or empty", () => {
    expect(gaugeLevel("in_stock")).toBe(3);
    expect(gaugeLevel("low_stock")).toBe(1);
    expect(gaugeLevel("out_of_stock")).toBe(0);
  });
});

describe("loadLine", () => {
  const base = { status: "confirmed" as const, payment_status: "paid" as const, fulfilment_status: "unfulfilled" as const, fulfilment_method: "delivery" as const };
  const states = (o: Parameters<typeof loadLine>[0]) => loadLine(o).stops.map((s) => `${s.key}:${s.state}`);
  it("marks the first unfinished stop as current", () => {
    expect(states(base)).toEqual(["placed:done", "paid:done", "prepared:current", "onTheWay:todo", "delivered:todo"]);
    expect(states({ ...base, status: "pending_payment", payment_status: "unpaid" })[1]).toBe("paid:current");
  });
  it("follows the drops on the road", () => {
    expect(states({ ...base, deliveries: [{ status: "out_for_delivery" }] }).slice(2)).toEqual(["prepared:done", "onTheWay:done", "delivered:current"]);
    expect(states({ ...base, deliveries: [{ status: "failed" }] })[3]).toBe("onTheWay:problem");
    expect(states({ ...base, fulfilment_status: "fulfilled" }).every((s) => s.endsWith("done"))).toBe(true);
  });
  it("uses pickup stops and stops short when cancelled", () => {
    expect(states({ ...base, fulfilment_method: "pickup", fulfilment_status: "ready_for_pickup" })).toEqual(["placed:done", "paid:done", "ready:done", "collected:current"]);
    const cancelled = loadLine({ ...base, status: "cancelled", payment_status: "unpaid" });
    expect(cancelled.stopped).toBe(true);
    expect(cancelled.stops.filter((s) => s.state === "current")).toHaveLength(0);
  });
});
