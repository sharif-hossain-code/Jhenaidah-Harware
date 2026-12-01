import { describe, expect, it } from "vitest";

import { canAnywhere, canInWarehouse, canOrganizationWide, formatDateTime } from "./permissions";
import type { Me } from "./types";

const me: Me = {
  id: "1",
  username: "mgr",
  first_name: "",
  last_name: "",
  email: "",
  preferred_language: "en",
  organization: { id: "o", name: "Org", currency: "QAR", time_zone: "Asia/Qatar" },
  permissions: {
    organization: ["organization.view"],
    branches: [{ id: "b", code: "DOH", name: "Doha", permissions: ["branches.view"] }],
    warehouses: [{ id: "w", code: "WH", name: "WH", permissions: ["warehouses.view"] }],
  },
};

describe("permission hints", () => {
  it("finds a permission in any scope", () => {
    expect(canAnywhere(me, "branches.view")).toBe(true);
    expect(canAnywhere(me, "warehouses.view")).toBe(true);
    expect(canAnywhere(me, "users.manage")).toBe(false);
    expect(canAnywhere(undefined, "branches.view")).toBe(false);
  });

  it("distinguishes organization-wide grants", () => {
    expect(canOrganizationWide(me, "organization.view")).toBe(true);
    expect(canOrganizationWide(me, "branches.view")).toBe(false);
  });
});

describe("canInWarehouse", () => {
  const branchUser: Me = {
    ...me,
    permissions: {
      organization: [],
      branches: [{ id: "b", code: "DOH", name: "Doha", permissions: ["inventory.transfer"] }],
      warehouses: [{ id: "w2", code: "CEN", name: "Central", permissions: ["inventory.receive"] }],
    },
  };
  it("follows warehouse and branch grants", () => {
    expect(canInWarehouse(branchUser, "inventory.transfer", { id: "w1", branch: "b" })).toBe(true);
    expect(canInWarehouse(branchUser, "inventory.transfer", { id: "w2", branch: null })).toBe(false);
    expect(canInWarehouse(branchUser, "inventory.receive", { id: "w2", branch: null })).toBe(true);
    expect(canInWarehouse(branchUser, "inventory.receive", undefined)).toBe(false);
  });
});

describe("formatDateTime", () => {
  it("shows UTC timestamps in Qatar time as DD/MM/YYYY", () => {
    expect(formatDateTime("2026-11-30T21:30:00Z")).toBe("01/12/2026, 00:30");
    expect(formatDateTime(null)).toBe("—");
  });
});
