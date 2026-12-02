/**
 * Warranty policies and claims (Phase 9). The backend decides coverage, quantities,
 * permissions and every step; these helpers only choose which steps to offer.
 */

export type WarrantyPolicy = {
  id: string;
  code: string;
  name: string;
  duration_months: number;
  terms: string;
  is_active: boolean;
  created_at: string;
};

export type WarrantyAssignment = {
  id: string;
  policy: string | null;
  policy_code: string | null;
  product: string | null;
  product_name: string | null;
  category: string | null;
  category_name: string | null;
  valid_from: string;
  valid_to: string | null;
};

export type CoverageLine = {
  source_type: "till" | "online" | "invoice";
  line: string;
  source_number: string;
  branch_code: string;
  sku: string;
  description: string;
  tracking: string;
  serials: string[];
  customer_name: string;
  purchased_on: string;
  policy_code: string | null;
  policy_name: string | null;
  warranty_ends_on: string | null;
  covered: boolean;
  claimable: string;
};

export type ClaimStatus =
  | "received"
  | "inspected"
  | "repair"
  | "replace"
  | "rejected"
  | "completed";

export type WarrantyClaim = {
  id: string;
  number: string;
  branch: string;
  branch_code: string;
  status: ClaimStatus;
  status_label: string;
  source_type: string;
  source_type_label: string;
  source_number: string;
  sku: string;
  description: string;
  serial_number: string | null;
  quantity: string;
  customer_name: string;
  customer_phone: string;
  problem: string;
  purchased_on: string;
  warranty_ends_on: string;
  policy_snapshot: {
    code?: string;
    name?: string;
    duration_months?: number;
    terms?: string;
  };
  inspection_note: string;
  decision_reason: string;
  decided_by_name: string | null;
  decided_at: string | null;
  replacement_warehouse_code: string | null;
  replacement_serial: string;
  completed_at: string | null;
  created_by_name: string | null;
  created_at: string;
  history: {
    id: string;
    action: string;
    status: string;
    status_label: string;
    note: string;
    recorded_by_name: string | null;
    created_at: string;
  }[];
};

export const CLAIM_STATUSES: [string, string][] = [
  ["open", "Open"],
  ["received", "Waiting for inspection"],
  ["inspected", "Waiting for a decision"],
  ["repair", "Approved: repair"],
  ["replace", "Approved: replace"],
  ["rejected", "Rejected"],
  ["completed", "Completed"],
];

export type ClaimAction =
  | "inspect"
  | "repair"
  | "replace"
  | "reject"
  | "complete";

export function claimActions(
  c: Pick<WarrantyClaim, "status">,
  can: { claim: boolean; approve: boolean },
): ClaimAction[] {
  const out: ClaimAction[] = [];
  if (c.status === "received" && can.claim) out.push("inspect");
  if (c.status === "inspected" && can.approve)
    out.push("repair", "replace", "reject");
  if (["repair", "replace", "rejected"].includes(c.status) && can.claim)
    out.push("complete");
  return out;
}

/** "Covered until 2027-12-02", "Ended 2026-01-01" or "No warranty". */
export function coverageLabel(
  line: Pick<CoverageLine, "policy_code" | "warranty_ends_on" | "covered">,
): string {
  if (!line.policy_code || !line.warranty_ends_on) return "No warranty";
  return line.covered
    ? `Covered until ${line.warranty_ends_on}`
    : `Ended ${line.warranty_ends_on}`;
}
