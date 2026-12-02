"use client";

import { useQuery } from "@tanstack/react-query";

import { api, type Paginated } from "./api";
import type { StockLocation, Warehouse } from "./types";

/* Inventory and purchasing types. Quantities and money are decimal strings. */

export type Tracking = "none" | "lot" | "serial";

type ItemFields = { variant: string; sku: string; item_name: string; unit: string; tracking: Tracking };

export type StockBalance = ItemFields & {
  id: number;
  warehouse: string;
  warehouse_code: string;
  location: string;
  location_code: string;
  lot: string | null;
  lot_number: string | null;
  on_hand: string;
  reserved: string;
  available: string;
  quarantine: string;
  damaged: string;
};

export type StockLevel = Omit<ItemFields, "tracking"> & {
  warehouse: string;
  warehouse_code: string;
  on_hand: string;
  reserved: string;
  available: string;
  quarantine: string;
  damaged: string;
  incoming: string;
  in_transit: string;
  min_quantity: string | null;
  reorder_quantity: string | null;
  low: boolean;
  suggested_order: string;
};

export type StockMovement = ItemFields & {
  id: number;
  posted_at: string;
  warehouse: string;
  warehouse_code: string;
  location_code: string;
  lot_number: string | null;
  movement_type: string;
  movement_type_label: string;
  bucket: string;
  quantity: string;
  bucket_balance_after: string;
  unit_cost?: string;
  value?: string;
  document_type: string;
  document_id: string;
  document_number: string;
  reversal_of: number | null;
  reversed: boolean;
  serials: string[];
  note: string;
  posted_by_name: string | null;
};

export type ReorderRule = ItemFields & {
  id: string;
  warehouse: string;
  warehouse_code: string;
  min_quantity: string;
  reorder_quantity: string;
};

type DocBase = { id: string; number: string; status: string; status_label: string; created_at: string; created_by_name: string | null; note: string };

export type TransferLine = ItemFields & {
  id: string;
  from_location: string;
  from_location_code: string;
  lot_number: string | null;
  quantity: string;
  serials: string[];
  dispatched_quantity: string;
  received_quantity: string;
  in_transit: string;
  unit_cost?: string;
};

export type Transfer = DocBase & {
  from_warehouse: string;
  from_warehouse_code: string;
  to_warehouse: string;
  to_warehouse_code: string;
  approved_by_name: string | null;
  approved_at: string | null;
  dispatched_by_name: string | null;
  dispatched_at: string | null;
  lines: TransferLine[];
};

export type AdjustmentLine = ItemFields & {
  id: string;
  location: string;
  location_code: string;
  lot_number: string;
  quantity: string;
  unit_cost?: string | null;
  serials: string[];
};

export type Adjustment = DocBase & {
  warehouse: string;
  warehouse_code: string;
  reason: string;
  reason_label: string;
  decided_by_name: string | null;
  decided_at: string | null;
  lines: AdjustmentLine[];
};

export type StocktakeLine = ItemFields & {
  id: string;
  location: string;
  location_code: string;
  lot_number: string | null;
  expected_quantity: string;
  counted_quantity: string | null;
  variance: string | null;
  posted_variance: string | null;
};

export type Stocktake = DocBase & {
  warehouse: string;
  warehouse_code: string;
  location: string | null;
  location_code: string | null;
  posted_by_name: string | null;
  posted_at: string | null;
  lines: StocktakeLine[];
};

export type OrderLine = ItemFields & {
  id: string;
  order_unit: string;
  order_unit_code: string;
  factor: string;
  quantity: string;
  unit_price?: string;
  discount_percent: string;
  net_unit_price?: string;
  line_total?: string;
  received_quantity: string;
  rejected_quantity: string;
  outstanding_quantity: string;
  note: string;
};

export type PurchaseOrder = DocBase & {
  supplier: string;
  supplier_code: string;
  supplier_name: string;
  warehouse: string;
  warehouse_code: string;
  currency: string;
  exchange_rate: string;
  expected_date: string | null;
  supplier_reference: string;
  total?: string;
  submitted_at: string | null;
  approved_by_name: string | null;
  approved_at: string | null;
  auto_approved: boolean;
  lines: OrderLine[];
};

export type GoodsReceipt = {
  id: string;
  number: string;
  purchase_order: string;
  order_number: string;
  supplier_name: string;
  warehouse_code: string;
  location_code: string;
  delivery_note: string;
  freight?: string;
  received_by_name: string | null;
  received_at: string;
  lines: (ItemFields & {
    id: string;
    order_unit_code: string;
    quantity: string;
    rejected_quantity: string;
    rejection_reason: string;
    lot_number: string | null;
    base_quantity: string;
    landed_unit_cost?: string;
    value?: string;
  })[];
};

export type SupplierInvoice = {
  id: string;
  number: string;
  supplier: string;
  supplier_name: string;
  purchase_order: string;
  order_number: string;
  supplier_invoice_number: string;
  invoice_date: string;
  due_date: string | null;
  status: "matched" | "mismatch" | "accepted" | "cancelled";
  status_label: string;
  currency: string;
  total: string;
  mismatches: { sku: string; kind: string; message: string }[];
  created_by_name: string | null;
  accepted_by_name: string | null;
  created_at: string;
};

export type PurchaseRequest = DocBase & {
  warehouse: string;
  warehouse_code: string;
  needed_by: string | null;
  decided_by_name: string | null;
  purchase_order: string | null;
  purchase_order_number: string | null;
  lines: (ItemFields & { id: string; quantity: string; note: string })[];
};

export type SupplierReturn = {
  id: string;
  number: string;
  supplier_name: string;
  warehouse_code: string;
  order_number: string | null;
  reason: string;
  created_by_name: string | null;
  created_at: string;
  lines: (ItemFields & { id: string; location_code: string; lot_number: string | null; quantity: string; value?: string })[];
};

export const ADJUSTMENT_REASONS = [
  { value: "count_correction", label: "Count correction", sign: "any" },
  { value: "found", label: "Found stock", sign: "in" },
  { value: "opening", label: "Opening stock", sign: "in" },
  { value: "damage", label: "Damaged (move to damaged)", sign: "in" },
  { value: "write_off", label: "Write off damaged stock", sign: "in" },
  { value: "theft_loss", label: "Theft or loss", sign: "out" },
  { value: "expiry", label: "Expired", sign: "out" },
  { value: "other", label: "Other", sign: "any" },
] as const;

/** Badge tone for a document status. */
export function statusTone(status: string): "neutral" | "success" | "danger" | "info" {
  if (["received", "posted", "matched", "accepted", "approved", "ordered", "completed", "restocked", "confirmed", "paid", "succeeded", "fulfilled", "ready_for_pickup", "delivered", "picked"].includes(status)) return "success";
  if (["cancelled", "rejected", "mismatch", "voided", "damaged", "expired", "failed"].includes(status)) return "danger";
  if (["draft", "closed", "unpaid", "unfulfilled", "not_required"].includes(status)) return "neutral";
  return "info";
}

/** Warehouses the caller may see (empty when they lack warehouses.view). */
export function useWarehouses() {
  return useQuery({
    queryKey: ["warehouses", "all"],
    queryFn: () =>
      api<Paginated<Warehouse>>("/warehouses/", { params: { is_active: "true" } })
        .then((p) => p.results)
        .catch(() => [] as Warehouse[]),
  });
}

/** Every active warehouse a transfer can be sent to, including ones the user cannot open. */
export function useTransferDestinations(enabled = true) {
  return useQuery({
    queryKey: ["stock-transfers", "destinations"],
    queryFn: () => api<Warehouse[]>("/stock-transfers/destinations/").catch(() => [] as Warehouse[]),
    enabled,
  });
}

export function useLocations(warehouse: string) {
  return useQuery({
    queryKey: ["stock-locations", warehouse],
    queryFn: () =>
      api<Paginated<StockLocation>>("/stock-locations/", { params: { warehouse } })
        .then((p) => p.results)
        .catch(() => [] as StockLocation[]),
    enabled: Boolean(warehouse),
  });
}

/** Where an item is held in a warehouse, for choosing the location (and lot) to take it from. */
export function useBalances(variant: string, warehouse: string) {
  return useQuery({
    queryKey: ["stock-balances", variant, warehouse],
    queryFn: () => api<Paginated<StockBalance>>("/stock-balances/", { params: { variant, warehouse } }).then((p) => p.results),
    enabled: Boolean(variant && warehouse),
  });
}

/** Signed decimal with at most `places` decimal places, e.g. "-3" or "1.44". */
export function isSignedDecimal(text: string, places = 4): boolean {
  const match = /^-?\d+(?:\.(\d+))?$/.exec(text.trim());
  return Boolean(match) && (match?.[1]?.length ?? 0) <= places && Number(text) !== 0;
}

export function splitSerials(text: string): string[] {
  return text
    .split(/[\s,]+/)
    .map((s) => s.trim())
    .filter(Boolean);
}

export function useSuppliers() {
  return useQuery({
    queryKey: ["suppliers", "active"],
    queryFn: () => api<Paginated<import("./types").Supplier>>("/suppliers/", { params: { is_active: "true" } }).then((p) => p.results),
  });
}
