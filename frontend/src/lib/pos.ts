"use client";

import { useQuery } from "@tanstack/react-query";

import { api, type Paginated } from "./api";

export type Register = {
  id: string;
  code: string;
  name: string;
  branch: string;
  branch_code: string;
  warehouse: string;
  warehouse_code: string;
  is_active: boolean;
  open_session: { id: string; number: string; opened_by: string; opened_at: string } | null;
};

export type RegisterSession = {
  id: string;
  number: string;
  register: string;
  register_code: string;
  register_name: string;
  branch: string;
  branch_code: string;
  warehouse: string;
  warehouse_code: string;
  status: "open" | "closed";
  status_label: string;
  opened_by: string;
  opened_by_id: string;
  opened_at: string;
  opening_float: string;
  closed_by: string | null;
  closed_at: string | null;
  expected_cash: string | null;
  counted_cash: string | null;
  difference: string | null;
  closing_note: string;
};

export type CashMovement = {
  id: string;
  kind: "paid_in" | "paid_out";
  kind_label: string;
  amount: string;
  reason: string;
  created_by: string;
  approved_by: string;
  created_at: string;
};

export type SessionReport = {
  session: RegisterSession;
  summary: {
    opening_float: string;
    sales_count: number;
    sales_total: string;
    discount_total: string;
    returns_count: number;
    by_method: Record<string, { taken: string; refunded: string; net: string }>;
    paid_in: string;
    paid_out: string;
    expected_cash: string;
  };
  cash_movements: CashMovement[];
  counted_cash: string | null;
  difference: string | null;
};

export type SaleLine = {
  id: string;
  line_no: number;
  variant: string;
  sku: string;
  /** Barcode for the unit sold (or the item), else the SKU: the code on the receipt. */
  barcode: string;
  item_name: string;
  item_name_ar: string;
  unit: string;
  unit_code: string;
  tracking: string;
  quantity: string;
  base_quantity: string;
  resolved_unit_price: string;
  unit_price: string;
  discount_amount: string;
  line_total: string;
  serials: string[];
  returned_quantity: string;
  refunded_amount: string;
  cost_value?: string;
};

export type SalePayment = {
  id: string;
  method: PaymentMethod;
  method_label: string;
  amount: string;
  tendered: string;
  change: string;
  reference: string;
};

export type Sale = {
  id: string;
  due_date?: string | null;
  number: string;
  status: "suspended" | "completed" | "voided";
  status_label: string;
  branch: string;
  branch_code: string;
  branch_name: string;
  branch_address: string;
  branch_phone: string;
  branch_address_ar: string;
  branch_email: string;
  receipt_footer: string;
  receipt_footer_ar: string;
  organization_name: string;
  organization_name_ar: string;
  warehouse: string;
  warehouse_code: string;
  session: string | null;
  session_number: string | null;
  register_code: string | null;
  customer: string | null;
  customer_code: string | null;
  customer_name: string;
  customer_phone: string;
  price_type: string;
  currency: string;
  subtotal: string;
  discount_total: string;
  total: string;
  paid_total: string;
  change_given: string;
  refunded_total: string;
  refundable: string;
  note: string;
  created_by: string | null;
  created_at: string;
  completed_at: string | null;
  completed_by: string | null;
  discount_approved_by: string | null;
  voided_at: string | null;
  voided_by: string | null;
  void_reason: string;
  lines: SaleLine[];
  payments: SalePayment[];
  returns: { id: string; number: string; refund_total: string; refund_method: string; created_at: string }[];
};

export type SaleListRow = {
  id: string;
  number: string;
  status: Sale["status"];
  status_label: string;
  branch: string;
  branch_code: string;
  register_code: string | null;
  customer: string | null;
  customer_name: string;
  total: string;
  discount_total: string;
  refunded_total: string;
  created_by: string | null;
  created_at: string;
  completed_at: string | null;
  item_count: number;
};

export type SaleReturn = {
  id: string;
  number: string;
  sale: string;
  sale_number: string;
  branch: string;
  branch_code: string;
  branch_name: string;
  warehouse: string;
  warehouse_code: string;
  customer_name: string;
  reason: string;
  refund_method: PaymentMethod;
  refund_method_label: string;
  refund_reference: string;
  refund_total: string;
  created_by: string;
  approved_by: string;
  created_at: string;
  lines: {
    id: string;
    sale_line: string;
    sku: string;
    item_name: string;
    unit_code: string;
    quantity: string;
    amount: string;
    serials: string[];
    disposition: "pending" | "restocked" | "damaged";
    disposition_label: string;
    disposition_by: string | null;
    disposition_at: string | null;
  }[];
};

export type QuoteLine = {
  variant: string;
  sku: string;
  item_name: string;
  unit: string;
  unit_code: string;
  quantity: string;
  resolved_unit_price: string;
  unit_price: string;
  discount_amount: string;
  line_total: string;
  source: string;
  needs_approval: boolean;
};

export type Quote = {
  lines: QuoteLine[];
  subtotal: string;
  discount_total: string;
  total: string;
  currency: string;
  needs_approval: boolean;
};

export type PaymentMethod = "cash" | "card" | "bank_transfer" | "on_account";

export const PAYMENT_METHODS: [PaymentMethod, string][] = [
  ["cash", "Cash"],
  ["card", "Card"],
  ["bank_transfer", "Bank transfer"],
  ["on_account", "On account"],
];

/** Payment methods offered at the till: "On account" only for a chosen customer. */
export function tillMethods(hasCustomer: boolean): [PaymentMethod, string][] {
  return PAYMENT_METHODS.filter(([m]) => m !== "on_account" || hasCustomer);
}

/** Card and transfer need a reference; cash and the customer's account do not. */
export function needsReference(method: PaymentMethod): boolean {
  return method === "card" || method === "bank_transfer";
}

export function methodLabel(method: string): string {
  return PAYMENT_METHODS.find(([m]) => m === method)?.[1] ?? method;
}

/** The caller's own open register session, or null. */
export function useCurrentSession() {
  return useQuery({
    queryKey: ["register-sessions", "current"],
    queryFn: async () => (await api<RegisterSession | undefined>("/register-sessions/current/")) ?? null,
  });
}

export function useRegisters(enabled = true) {
  return useQuery({
    queryKey: ["registers"],
    queryFn: () => api<Paginated<Register>>("/registers/", { params: { active: "true" } }).then((p) => p.results),
    enabled,
  });
}

/** A fresh key for one checkout or refund attempt; retries reuse it. */
export function newIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) return crypto.randomUUID().replace(/-/g, "");
  return `${Date.now().toString(16)}${Math.random().toString(16).slice(2)}`.padEnd(16, "0");
}
