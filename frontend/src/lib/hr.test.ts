import { describe, expect, it } from "vitest";

import {
  leaveActions,
  leaveDays,
  monthLabel,
  qatarInstant,
  qatarTime,
  workedLabel,
} from "./hr";

describe("hr helpers", () => {
  it("builds and reads Qatar times", () => {
    const iso = qatarInstant("2026-12-02", "08:05");
    expect(iso).toBe("2026-12-02T08:05:00+03:00");
    expect(qatarTime(new Date(iso).toISOString())).toBe("08:05");
    expect(qatarTime(null)).toBe("");
  });

  it("counts leave days inclusively", () => {
    expect(leaveDays("2026-12-01", "2026-12-02")).toBe(2);
    expect(leaveDays("2026-12-31", "2027-01-01")).toBe(2);
    expect(leaveDays("2026-12-02", "2026-12-01")).toBe(0);
  });

  it("labels worked time and months", () => {
    expect(workedLabel(480)).toBe("8 h");
    expect(workedLabel(455)).toBe("7 h 35 min");
    expect(workedLabel(null)).toBe("");
    expect(monthLabel(2026, 12)).toBe("December 2026");
  });

  it("offers leave steps by permission", () => {
    expect(
      leaveActions({ status: "requested" }, { manage: true, decide: false }),
    ).toEqual(["cancel"]);
    expect(
      leaveActions({ status: "requested" }, { manage: false, decide: true }),
    ).toEqual(["approve", "reject", "cancel"]);
    expect(
      leaveActions({ status: "approved" }, { manage: true, decide: false }),
    ).toEqual([]);
    expect(
      leaveActions({ status: "approved" }, { manage: false, decide: true }),
    ).toEqual(["cancel"]);
    expect(
      leaveActions({ status: "rejected" }, { manage: true, decide: true }),
    ).toEqual([]);
  });
});
