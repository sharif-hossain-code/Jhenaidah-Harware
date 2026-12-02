/**
 * Quotations, sales orders, invoices and customer accounts (Phase 8).
 *
 * The backend prices every line, checks credit and decides every transition; the
 * helpers here only choose which buttons to offer and format what the API returns.
 */

import { useQuery } from "@tanstack/react-query";

import { api, ApiError } from "./api";

export type DocumentLine = {
  id: string;
  line_no: number;
  variant: string;
  sku: string;
  description: string;
  unit: string;
  unit_code: string;
  quantity: string;
  factor: string;
  base_quantity: string;
  resolved_unit_price: string;
  unit_price: string;
  line_total: string;
  discount_percent: string;
  price_source: string;
  price_list_code: string;
};

type Header = {
  id: string;
  number: string;
  status: string;
  status_label: string;
  branch: string;
  branch_code: string;
  warehouse: string;
  warehouse_code: string;
  customer: string;
  customer_code: string;
  customer_name: string;
  contact: string | null;
  contact_name: string;
  address: string | null;
  address_text: string;
  project_name: string;
  customer_reference: string;
  payment_terms_days: number;
  terms: string;
  note: string;
  currency: string;
  subtotal: string;
  discount_total: string;
  total: string;
  created_by_name: string;
  created_at: string;
};

export type Quotation = Header & {
  valid_until: string;
  is_expired: boolean;
  needs_approval: boolean;
  submitted_at: string | null;
  approved_at: string | null;
  approved_by_name: string;
  approval_note: string;
  rejected_reason: string;
  accepted_at: string | null;
  cancelled_reason: string;
  sales_order: string | null;
  sales_order_number: string;
  lines: (DocumentLine & { needs_approval: boolean })[];
};

export type OrderLine = DocumentLine & {
  invoiced_quantity: string;
  invoiced_amount: string;
  remaining_quantity: string;
};

export type InvoiceSummary = { id: string; number: string; date: string; due_date: string; total: string };

export type SalesOrder = Header & {
  quotation: string | null;
  quotation_number: string;
  invoiced_total: string;
  confirmed_at: string | null;
  confirmed_by_name: string;
  credit_override_reason: string;
  cancelled_at: string | null;
  cancelled_reason: string;
  lines: OrderLine[];
  invoices: InvoiceSummary[];
};

export type SalesInvoice = {
  id: string;
  number: string;
  date: string;
  due_date: string;
  order: string;
  order_number: string;
  customer_name: string;
  branch_code: string;
  currency: string;
  subtotal: string;
  discount_total: string;
  total: string;
};

export type InvoiceLine = {
  id: string;
  line_no: number;
  description: string;
  sku: string;
  unit_code: string;
  quantity: string;
  unit_price: string;
  line_total: string;
  credited_quantity: string;
  credited_amount: string;
};

export type CreditNote = {
  id: string;
  number: string;
  date: string;
  invoice_number: string;
  reason: string;
  total: string;
  created_by_name: string;
  lines: {
    id: string;
    invoice_line: string;
    description: string;
    quantity: string;
    amount: string;
    restocked: boolean;
    /** "" when nothing came back; otherwise pending until inspected. */
    disposition: "" | "pending" | "restocked" | "damaged";
    disposition_label: string;
    disposition_by: string | null;
    disposition_at: string | null;
  }[];
};

export type SalesInvoiceDetail = SalesInvoice & {
  branch: string;
  warehouse: string;
  credited_total: string;
  note: string;
  created_by_name: string;
  lines: InvoiceLine[];
  credit_notes: CreditNote[];
};

/** Lines and quantities for a credit note; empty or zero quantities are left out. */
export function creditNoteLines(lines: Pick<InvoiceLine, "id">[], quantities: Record<string, string>, restock: Record<string, boolean>) {
  return lines
    .filter((l) => (quantities[l.id] ?? "").trim() !== "" && Number(quantities[l.id]) > 0)
    .map((l) => ({ invoice_line: l.id, quantity: quantities[l.id].trim(), restock: restock[l.id] ?? true }));
}

export type Credit = {
  credit_limit: string;
  receivable: string;
  unposted_invoices: string;
  open_orders: string;
  exposure: string;
  available: string;
  overdue: string;
  on_hold: boolean;
  hold_reason: string;
  payment_terms_days: number;
};

export type CreditCheck = Credit & { order_amount: string; exposure_after: string; within_limit: boolean };

export type Places = {
  branches: { id: string; code: string; name: string }[];
  warehouses: { id: string; code: string; name: string; branch: string | null }[];
};

export const QUOTATION_STATUSES: [string, string][] = [
  ["draft", "Draft"],
  ["pending_approval", "Waiting for approval"],
  ["approved", "Approved"],
  ["accepted", "Accepted by the customer"],
  ["rejected", "Rejected"],
  ["converted", "Converted to an order"],
  ["cancelled", "Cancelled"],
];

export const ORDER_STATUSES: [string, string][] = [
  ["draft", "Draft"],
  ["confirmed", "Confirmed"],
  ["partly_invoiced", "Partly invoiced"],
  ["invoiced", "Invoiced"],
  ["cancelled", "Cancelled"],
];

export const COMMUNICATION_KINDS: [string, string][] = [
  ["call", "Phone call"],
  ["email", "Email"],
  ["visit", "Visit"],
  ["meeting", "Meeting"],
  ["note", "Note"],
];

export type QuotationAction = "edit" | "submit" | "approve" | "reject" | "revise" | "accept" | "convert" | "cancel";

/**
 * The steps to offer on a quotation, given what the user may do in its branch. A hint
 * only: the backend checks the state and the permission again.
 */
export function quotationActions(
  q: Pick<Quotation, "status" | "is_expired">,
  can: { create: boolean; approve: boolean },
): QuotationAction[] {
  const out: QuotationAction[] = [];
  if (can.create) {
    if (q.status === "draft") out.push("edit", "submit");
    if (["pending_approval", "approved", "rejected"].includes(q.status)) out.push("revise");
    if (q.status === "approved" && !q.is_expired) out.push("accept");
    if (q.status === "accepted") out.push("convert");
  }
  if (can.approve && q.status === "pending_approval") out.push("approve", "reject");
  if (can.create && ["draft", "pending_approval", "approved", "accepted", "rejected"].includes(q.status)) out.push("cancel");
  return out;
}

/** A refused credit check (409) with the figures the backend sent, or null. */
export function creditRefusal(error: unknown): { code: string; message: string; credit: Credit | null } | null {
  if (!(error instanceof ApiError) || error.status !== 409) return null;
  const { code, message, details } = error.body;
  if (code !== "credit_limit_exceeded" && code !== "credit_hold") return null;
  const credit = details && typeof details === "object" && "credit" in details ? ((details as { credit: Credit }).credit ?? null) : null;
  return { code, message, credit };
}

/**
 * The body for invoicing an order. Empty or zero quantities are left out; when
 * every remaining quantity is invoiced, no lines are sent so the backend takes the
 * exact remainder (no rounding left on the order).
 */
export function invoiceBody(lines: Pick<OrderLine, "id" | "remaining_quantity">[], quantities: Record<string, string>, date: string) {
  const chosen = lines
    .map((l) => ({ order_line: l.id, quantity: (quantities[l.id] ?? "").trim(), remaining: l.remaining_quantity }))
    .filter((l) => l.quantity !== "" && Number(l.quantity) > 0);
  const everything =
    lines.every((l) => Number(l.remaining_quantity) === 0 || chosen.some((c) => c.order_line === l.id)) &&
    chosen.every((c) => sameDecimal(c.quantity, c.remaining));
  return {
    ...(date ? { date } : {}),
    ...(everything ? {} : { lines: chosen.map(({ order_line, quantity }) => ({ order_line, quantity })) }),
  };
}

/** "5" and "5.0000" are the same quantity. */
export function sameDecimal(a: string, b: string): boolean {
  return toUnits(a) === toUnits(b);
}

// Exact 4-place arithmetic on decimal strings (BigInt, no floats).
const PLACES = 4;
const SCALE = BigInt(10 ** PLACES);
const ZERO = BigInt(0);

function toUnits(text: string): bigint {
  const value = text.trim();
  const match = /^(-?)(\d+)(?:\.(\d+))?$/.exec(value);
  if (!match) throw new Error(`Not a decimal: ${text}`);
  const [, sign, whole, fraction = ""] = match;
  const units = BigInt(whole) * SCALE + BigInt(fraction.slice(0, PLACES).padEnd(PLACES, "0"));
  return sign ? -units : units;
}

function fromUnits(units: bigint): string {
  const negative = units < ZERO;
  const abs = negative ? -units : units;
  const cents = (abs + BigInt(50)) / BigInt(100); // half up to 2 places
  return `${negative ? "-" : ""}${cents / BigInt(100)}.${(cents % BigInt(100)).toString().padStart(2, "0")}`;
}

export const AGEING_BUCKETS = ["Not due", "1–30 days", "31–60 days", "61–90 days", "Over 90 days"] as const;

/** Open invoices summed by how many days they are past due, to 2 places. */
export function ageing(items: { balance: string; days_overdue: number }[]): { label: string; amount: string }[] {
  const sums = AGEING_BUCKETS.map(() => ZERO);
  for (const item of items) {
    const d = item.days_overdue;
    const bucket = d <= 0 ? 0 : d <= 30 ? 1 : d <= 60 ? 2 : d <= 90 ? 3 : 4;
    sums[bucket] += toUnits(item.balance);
  }
  return AGEING_BUCKETS.map((label, i) => ({ label, amount: fromUnits(sums[i]) }));
}

/** Where the caller may take quotations and orders. */
export function usePlaces(enabled = true) {
  return useQuery({
    queryKey: ["sales-orders", "places"],
    queryFn: () => api<Places>("/sales-orders/places/"),
    enabled,
    staleTime: 60_000,
  });
}
