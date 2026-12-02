import { describe, expect, it } from "vitest";

import { claimActions, coverageLabel } from "./warranty";

describe("claimActions", () => {
  const both = { claim: true, approve: true };
  it("follows the claim through its steps", () => {
    expect(claimActions({ status: "received" }, both)).toEqual(["inspect"]);
    expect(claimActions({ status: "inspected" }, both)).toEqual([
      "repair",
      "replace",
      "reject",
    ]);
    expect(
      claimActions({ status: "inspected" }, { claim: true, approve: false }),
    ).toEqual([]);
    expect(claimActions({ status: "replace" }, both)).toEqual(["complete"]);
    expect(claimActions({ status: "completed" }, both)).toEqual([]);
  });
});

describe("coverageLabel", () => {
  it("names the end of cover", () => {
    expect(
      coverageLabel({
        policy_code: "T",
        warranty_ends_on: "2027-12-02",
        covered: true,
      }),
    ).toBe("Covered until 2027-12-02");
    expect(
      coverageLabel({
        policy_code: "T",
        warranty_ends_on: "2026-01-01",
        covered: false,
      }),
    ).toBe("Ended 2026-01-01");
    expect(
      coverageLabel({
        policy_code: null,
        warranty_ends_on: null,
        covered: false,
      }),
    ).toBe("No warranty");
  });
});
