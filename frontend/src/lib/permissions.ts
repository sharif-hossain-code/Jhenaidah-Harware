import type { Me } from "./types";

/**
 * UI hint only: should this navigation item or button be shown?
 * The backend re-checks every request, so hiding is never the protection.
 */
export function canAnywhere(me: Me | undefined, code: string): boolean {
  if (!me) return false;
  const { organization, branches, warehouses } = me.permissions;
  return (
    organization.includes(code) ||
    branches.some((b) => b.permissions.includes(code)) ||
    warehouses.some((w) => w.permissions.includes(code))
  );
}

/** UI hint: may the user use `code` in this warehouse (directly, via its branch, or organization-wide)? */
export function canInWarehouse(
  me: Me | undefined,
  code: string,
  warehouse: { id: string; branch: string | null } | undefined,
): boolean {
  if (!me || !warehouse) return false;
  const { organization, branches, warehouses } = me.permissions;
  return (
    organization.includes(code) ||
    warehouses.some((w) => w.id === warehouse.id && w.permissions.includes(code)) ||
    branches.some((b) => b.id === warehouse.branch && b.permissions.includes(code))
  );
}

/** UI hint: may the user use `code` in this branch (or organization-wide)? */
export function canInBranch(me: Me | undefined, code: string, branchId: string | undefined): boolean {
  if (!me || !branchId) return false;
  const { organization, branches } = me.permissions;
  return organization.includes(code) || branches.some((b) => b.id === branchId && b.permissions.includes(code));
}

export function canOrganizationWide(me: Me | undefined, code: string): boolean {
  return Boolean(me?.permissions.organization.includes(code));
}

const QATAR_DATE_TIME = new Intl.DateTimeFormat("en-GB", {
  timeZone: "Asia/Qatar",
  day: "2-digit",
  month: "2-digit",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
});

/** DD/MM/YYYY, HH:MM in the business time zone (timestamps are stored in UTC). */
export function formatDateTime(iso: string | null, timeZone = "Asia/Qatar"): string {
  if (!iso) return "—";
  const formatter =
    timeZone === "Asia/Qatar"
      ? QATAR_DATE_TIME
      : new Intl.DateTimeFormat("en-GB", { timeZone, dateStyle: "short", timeStyle: "short" });
  return formatter.format(new Date(iso));
}
