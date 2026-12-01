import { describe, expect, it } from "vitest";

import { deliveryActions, hasPositive, qatarToday } from "./delivery";

describe("deliveryActions", () => {
  it("offers dispatch only once scheduled", () => {
    expect(deliveryActions("planned")).toMatchObject({ schedule: true, dispatch: false, complete: false });
    expect(deliveryActions("scheduled")).toMatchObject({ schedule: true, dispatch: true, cancel: true });
  });

  it("never cancels a delivery on the road", () => {
    expect(deliveryActions("out_for_delivery")).toEqual({ schedule: false, dispatch: false, complete: true, fail: true, cancel: false });
  });

  it("reschedules a failed delivery and closes finished ones", () => {
    expect(deliveryActions("failed")).toMatchObject({ schedule: true, complete: false });
    expect(Object.values(deliveryActions("delivered")).some(Boolean)).toBe(false);
    expect(Object.values(deliveryActions("cancelled")).some(Boolean)).toBe(false);
  });
});

describe("helpers", () => {
  it("uses the Qatar date, not UTC", () => {
    // 22:30 UTC on 1 Dec is 01:30 on 2 Dec in Qatar.
    expect(qatarToday(new Date("2026-12-01T22:30:00Z"))).toBe("2026-12-02");
  });

  it("finds a positive amount", () => {
    expect(hasPositive({ a: "0.0000", b: "-1" })).toBe(false);
    expect(hasPositive({ a: "0.0000", b: "2.5000" })).toBe(true);
    expect(hasPositive(undefined)).toBe(false);
  });
});
