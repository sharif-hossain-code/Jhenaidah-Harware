/**
 * Returns of online orders (Phase 9). The backend checks eligibility, quantities,
 * permissions and every transition; these helpers only choose which steps to offer.
 */

export type ReturnLine = {
  id: string;
  order_line: string;
  line_no: number;
  sku: string;
  description: string;
  unit_code: string;
  quantity: string;
  amount: string;
  disposition: "" | "pending" | "restocked" | "damaged";
  disposition_label: string;
  disposition_by: string | null;
  disposition_at: string | null;
};

export type ReturnStatus =
  | "requested"
  | "authorised"
  | "rejected"
  | "received"
  | "refunded"
  | "cancelled";

export type ReturnRequest = {
  id: string;
  number: string;
  order: string;
  order_number: string;
  customer_name: string;
  branch: string;
  branch_code: string;
  warehouse: string;
  warehouse_code: string;
  status: ReturnStatus;
  status_label: string;
  reason: string;
  reason_label: string;
  note: string;
  total: string;
  policy_snapshot: { window_days?: number; allow_change_of_mind?: boolean };
  requested_by_name: string | null;
  created_at: string;
  decided_by_name: string | null;
  decided_at: string | null;
  decision_note: string;
  received_by_name: string | null;
  received_at: string | null;
  refunded_at: string | null;
  refund_status: "pending" | "succeeded" | "failed" | null;
  refund_status_label: string | null;
  lines: ReturnLine[];
};

export type Returnable = {
  order: string;
  order_number: string;
  handed_over_on: string | null;
  window_days: number;
  lines: {
    order_line: string;
    sku: string;
    description: string;
    unit_code: string;
    unit_price: string;
    delivered: string;
    returnable: string;
  }[];
};

export const RETURN_REASONS: [string, string][] = [
  ["defective", "Faulty"],
  ["damaged_in_transit", "Damaged on delivery"],
  ["wrong_item", "Wrong item sent"],
  ["not_as_described", "Not as described"],
  ["change_of_mind", "No longer needed"],
  ["other", "Other"],
];

export const RETURN_STATUSES: [string, string][] = [
  ["open", "Open"],
  ["requested", "Waiting for authorisation"],
  ["authorised", "Authorised, waiting for the goods"],
  ["received", "Goods received"],
  ["refunded", "Refunded"],
  ["rejected", "Rejected"],
  ["cancelled", "Cancelled"],
];

export type ReturnAction =
  | "authorise"
  | "reject"
  | "cancel"
  | "receive"
  | "refund"
  | "retry_refund";

/** Steps to offer, given the permissions in the return's branch and warehouse. A hint only. */
export function returnActions(
  r: Pick<ReturnRequest, "status" | "lines" | "refund_status">,
  can: { create: boolean; refund: boolean; receive: boolean },
): ReturnAction[] {
  const out: ReturnAction[] = [];
  if (r.status === "requested" && can.refund) out.push("authorise", "reject");
  if (r.status === "authorised" && can.receive) out.push("receive");
  if (
    r.status === "received" &&
    can.refund &&
    r.lines.every((l) => l.disposition !== "pending")
  )
    out.push("refund");
  if (
    r.status === "refunded" &&
    can.refund &&
    (r.refund_status === "failed" || r.refund_status === null)
  )
    out.push("retry_refund");
  if (["requested", "authorised"].includes(r.status) && can.create)
    out.push("cancel");
  return out;
}

/** Lines to send when asking for a return; empty or zero quantities are left out. */
export function returnLines(
  quantities: Record<string, string>,
): { order_line: string; quantity: string }[] {
  return Object.entries(quantities)
    .map(([order_line, q]) => ({ order_line, quantity: q.trim() }))
    .filter((l) => l.quantity !== "" && Number(l.quantity) > 0);
}
