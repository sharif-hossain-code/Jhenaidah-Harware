/** Accounting (ERP). The backend posts, validates and computes every figure; these
 * helpers only display amounts and check a draft journal before it is sent. */

import { useQuery } from "@tanstack/react-query";

import { api } from "./api";

export type Account = {
  id: string;
  code: string;
  name: string;
  name_ar: string;
  type: "asset" | "liability" | "equity" | "income" | "expense";
  category: string;
  category_label: string;
  is_control: boolean;
  is_active: boolean;
  description: string;
};

export const CATEGORIES: [string, string][] = [
  ["cash_bank", "Cash and bank"],
  ["receivable", "Receivables"],
  ["inventory", "Inventory"],
  ["current_asset", "Other current assets"],
  ["fixed_asset", "Fixed assets"],
  ["payable", "Payables"],
  ["current_liability", "Other current liabilities"],
  ["long_term_liability", "Long-term liabilities"],
  ["equity", "Equity"],
  ["revenue", "Revenue"],
  ["other_income", "Other income"],
  ["cost_of_sales", "Cost of sales"],
  ["expense", "Operating expenses"],
];

export type Period = {
  id: string;
  fiscal_year: string;
  fiscal_year_name: string;
  number: number;
  name: string;
  start_date: string;
  end_date: string;
  status: "open" | "closed" | "locked";
  closed_at: string | null;
  locked_at: string | null;
  unposted_events?: number;
  draft_journals?: number;
  journal_count?: number;
};

export type FiscalYear = { id: string; name: string; start_date: string; end_date: string; periods: Period[] };

export type JournalLine = {
  id: number;
  line_no: number;
  account: string;
  account_code: string;
  account_name: string;
  debit: string;
  credit: string;
  description: string;
  branch: string | null;
  branch_code: string;
  reference: string;
  party_name: string;
  due_date: string | null;
};

export type Journal = {
  id: string;
  number: string;
  date: string;
  period_name: string;
  kind: "automatic" | "manual" | "reversal" | "document";
  status: "draft" | "posted";
  source_type: string;
  source_number: string;
  memo: string;
  currency: string;
  total: string;
  reversal_of: string | null;
  reversal_of_number: string;
  reversed_by: string | null;
  reversed_by_number: string;
  created_by_name: string;
  posted_by_name: string;
  posted_at: string | null;
  lines?: JournalLine[];
  debit_total?: string;
  credit_total?: string;
};

export type PostingEvent = {
  id: number;
  kind: string;
  kind_label: string;
  source_number: string;
  occurred_at: string;
  date: string;
  status: "pending" | "posted" | "failed" | "skipped";
  attempts: number;
  error_code: string;
  error: string;
  post_on: string | null;
  journal: string | null;
  journal_number: string;
};

export type CashBank = {
  id: string;
  name: string;
  kind: "cash" | "bank" | "clearing";
  account: string;
  account_code: string;
  account_name: string;
  branch: string | null;
  bank_name: string;
  account_reference: string;
  is_active: boolean;
};

export type OpenItem = {
  party_id: string | null;
  party_name: string;
  reference: string;
  date: string;
  due_date: string | null;
  balance: string;
};

export const SOURCE_LABELS: Record<string, string> = {
  stock: "Stock movements",
  pos_sale: "Till sale",
  sale_return: "Till return",
  cash_movement: "Till cash in/out",
  session_close: "Till count",
  online_payment: "Online payment",
  online_refund: "Online refund",
  delivery: "Delivery",
  pickup: "Collected order",
  supplier_invoice: "Supplier bill",
  supplier_invoice_cancel: "Cancelled bill",
  expense: "Expense",
  expense_void: "Voided expense",
  partner_payment: "Payment",
  partner_payment_void: "Voided payment",
  reversal: "Reversal",
  "": "Manual",
};

export function sourceLabel(sourceType: string): string {
  return SOURCE_LABELS[sourceType] ?? sourceType;
}

export function periodTone(status: Period["status"]): "success" | "neutral" | "danger" {
  return status === "open" ? "success" : status === "locked" ? "danger" : "neutral";
}

export function eventTone(status: PostingEvent["status"]): "success" | "danger" | "info" | "neutral" {
  return status === "posted" ? "success" : status === "failed" ? "danger" : status === "pending" ? "info" : "neutral";
}

// --- Amounts ------------------------------------------------------------------------
// Ledger amounts have 4 decimal places. They are compared as whole ten-thousandths
// (BigInt) so a draft can be checked without floating-point error.

const AMOUNT = /^-?\d+(?:\.(\d{1,4}))?$/;
const ZERO = BigInt(0);
const SCALE = BigInt(10000);

export function isAmount(text: string): boolean {
  const t = text.trim();
  return AMOUNT.test(t) && !t.startsWith("-");
}

export function toUnits(text: string): bigint {
  const value = text.trim();
  if (!value) return ZERO;
  if (!AMOUNT.test(value)) throw new Error(`Not an amount: ${text}`);
  const negative = value.startsWith("-");
  const [whole, fraction = ""] = value.replace("-", "").split(".");
  const units = BigInt(whole) * SCALE + BigInt(fraction.padEnd(4, "0"));
  return negative ? -units : units;
}

export function fromUnits(units: bigint, places = 2): string {
  const negative = units < ZERO;
  const abs = negative ? -units : units;
  const whole = abs / SCALE;
  const fraction = (abs % SCALE).toString().padStart(4, "0").slice(0, places);
  return `${negative ? "-" : ""}${whole}${places ? `.${fraction}` : ""}`;
}

/** "12345.6789" → "12,345.68" (half away from zero); "-5" → "(5.00)". Display only. */
export function formatAmount(value: string | null | undefined, { brackets = true } = {}): string {
  if (value === null || value === undefined || value === "") return "—";
  if (!AMOUNT.test(value.trim())) return value;
  let units = toUnits(value);
  const negative = units < ZERO;
  if (negative) units = -units;
  const fifty = BigInt(50);
  const hundred = BigInt(100);
  const cents = (units + fifty) / hundred;
  const whole = (cents / hundred).toString().replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  const text = `${whole}.${(cents % hundred).toString().padStart(2, "0")}`;
  if (!negative || cents === ZERO) return text;
  return brackets ? `(${text})` : `-${text}`;
}

export type DraftLine = { account: string; debit: string; credit: string; description: string; branch: string };

export type DraftCheck = { debit: string; credit: string; difference: string; balanced: boolean; problems: string[] };

/** Check a manual journal before sending it. The backend checks again and decides. */
export function checkDraft(lines: DraftLine[]): DraftCheck {
  const problems: string[] = [];
  let debit = ZERO;
  let credit = ZERO;
  let used = 0;
  lines.forEach((line, i) => {
    const d = line.debit.trim();
    const c = line.credit.trim();
    if (!line.account && !d && !c) return;
    used += 1;
    if (!line.account) problems.push(`Line ${i + 1}: choose an account.`);
    if ((d && !isAmount(d)) || (c && !isAmount(c))) {
      problems.push(`Line ${i + 1}: amounts have at most 4 decimal places.`);
      return;
    }
    const dv = toUnits(d);
    const cv = toUnits(c);
    if ((dv > ZERO) === (cv > ZERO)) problems.push(`Line ${i + 1}: enter either a debit or a credit.`);
    debit += dv;
    credit += cv;
  });
  if (used < 2) problems.push("A journal needs at least two lines.");
  const balanced = debit === credit && debit > ZERO;
  if (!balanced && used >= 2) problems.push("Debits and credits must be equal.");
  return {
    debit: fromUnits(debit, 4),
    credit: fromUnits(credit, 4),
    difference: fromUnits(debit - credit, 4),
    balanced,
    problems,
  };
}

/** Allocations cannot add up to more than the payment, nor exceed an item's balance. */
export function checkAllocations(amount: string, allocations: { reference: string; amount: string; balance: string }[]): string[] {
  const problems: string[] = [];
  let total = ZERO;
  for (const a of allocations) {
    if (!a.amount.trim()) continue;
    if (!isAmount(a.amount)) {
      problems.push(`${a.reference}: enter an amount.`);
      continue;
    }
    const value = toUnits(a.amount);
    if (value > toUnits(a.balance)) problems.push(`${a.reference}: only ${formatAmount(a.balance)} is left to settle.`);
    total += value;
  }
  if (amount.trim() && isAmount(amount) && total > toUnits(amount)) problems.push("Allocations add up to more than the payment.");
  return problems;
}

export function useAccounts(params: Record<string, string> = {}) {
  return useQuery({
    queryKey: ["/accounting/accounts/", params],
    queryFn: () => api<Account[]>("/accounting/accounts/", { params }),
  });
}

export function useCashBank() {
  return useQuery({
    queryKey: ["/accounting/cash-bank-accounts/"],
    queryFn: () => api<CashBank[]>("/accounting/cash-bank-accounts/"),
  });
}

export function monthStart(today: string): string {
  return `${today.slice(0, 8)}01`;
}
