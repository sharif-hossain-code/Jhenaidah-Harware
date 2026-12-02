/** Fulfilment and delivery (ERP). The backend decides what each user may do; these
 * helpers only choose which buttons to show. */

export type DeliveryStatus = "planned" | "scheduled" | "out_for_delivery" | "delivered" | "failed" | "cancelled";

export const SLOTS = [
  ["morning", "Morning (8:00 to 12:00)"],
  ["afternoon", "Afternoon (12:00 to 16:00)"],
  ["evening", "Evening (16:00 to 20:00)"],
] as const;

export const FAILURE_REASONS = [
  ["nobody_at_site", "Nobody at the site"],
  ["wrong_address", "Address not found"],
  ["access", "Site not accessible"],
  ["refused", "Customer refused the goods"],
  ["damaged", "Goods damaged on the way"],
  ["vehicle", "Vehicle problem"],
  ["other", "Other"],
] as const;

export type DeliveryRow = {
  id: string;
  number: string;
  status: DeliveryStatus;
  status_label: string;
  order: string;
  order_number: string;
  contact_name: string;
  contact_phone: string;
  area: string;
  warehouse: string;
  warehouse_code: string;
  zone: string | null;
  zone_code: string | null;
  scheduled_date: string | null;
  slot: string;
  slot_label: string;
  driver: string | null;
  driver_name: string | null;
  vehicle: string | null;
  vehicle_plate: string | null;
  weight_kg: string;
  attempts: number;
  dispatched_at: string | null;
  delivered_at: string | null;
  failure_reason: string;
  created_at: string;
};

export type Delivery = DeliveryRow & {
  failure_reason_label: string;
  failure_note: string;
  cancel_reason: string;
  delivery_address: Record<string, string>;
  order_note: string;
  driver_phone: string | null;
  lines: {
    id: string;
    order_line: string;
    line_no: number;
    sku: string;
    name: string;
    name_ar: string;
    base_unit: string;
    quantity: string;
    delivered_quantity: string;
  }[];
  events: { status: string; status_label: string; note: string; user: string | null; at: string }[];
  proof: {
    recipient_name: string;
    note: string;
    latitude: string | null;
    longitude: string | null;
    recorded_by: string | null;
    recorded_at: string;
    signature_url: string | null;
    photo_url: string | null;
  } | null;
  created_by: string | null;
};

export type PickList = {
  id: string;
  number: string;
  status: "open" | "picked" | "cancelled";
  status_label: string;
  order: string;
  order_number: string;
  contact_name: string;
  warehouse: string;
  warehouse_code: string;
  note: string;
  created_by: string | null;
  created_at: string;
  picked_by: string | null;
  picked_at: string | null;
  lines: {
    id: string;
    line_no: number;
    sku: string;
    name: string;
    base_unit: string;
    location_code: string;
    lot_number: string | null;
    quantity: string;
    picked_quantity: string;
  }[];
};

export type Zone = {
  id: string;
  code: string;
  name: string;
  name_ar: string;
  areas: string;
  areas_ar: string;
  base_fee: string;
  free_over: string | null;
  heavy_over_kg: string | null;
  heavy_fee: string;
  sort_order: number;
  is_active: boolean;
};

export type Driver = {
  id: string;
  name: string;
  phone: string;
  licence_number: string;
  branch: string;
  branch_code: string;
  user: string | null;
  username: string | null;
  is_active: boolean;
};

export type Vehicle = {
  id: string;
  plate_number: string;
  kind: "van" | "pickup" | "truck" | "flatbed";
  kind_label: string;
  capacity_kg: string;
  branch: string;
  branch_code: string;
  is_active: boolean;
};

export type OrderSummary = {
  id: string;
  number: string;
  contact_name: string;
  area: string;
  confirmed_at: string | null;
  fulfilment_status: string;
  open_pick_list?: string | null;
};

export type Dashboard = {
  date: string;
  by_status: Record<DeliveryStatus, number>;
  by_driver: { driver: string; vehicle: string | null; total: number; delivered: number; failed: number; out: number; weight_kg: string }[];
  orders_to_pick: OrderSummary[];
  orders_to_plan: OrderSummary[];
  unscheduled: DeliveryRow[];
  to_reschedule: DeliveryRow[];
  partly_delivered_orders: number;
};

export type ReportRow = {
  id: string | null;
  name: string;
  total: number;
  delivered: number;
  open: number;
  failed_attempts: number;
  first_attempt_rate: string | null;
  delivered_weight_kg: string;
};

/** Which steps fit the delivery's status (the backend checks again). */
export function deliveryActions(status: DeliveryStatus) {
  return {
    schedule: status === "planned" || status === "scheduled" || status === "failed",
    dispatch: status === "scheduled",
    complete: status === "out_for_delivery",
    fail: status === "out_for_delivery",
    cancel: status === "planned" || status === "scheduled" || status === "failed",
  };
}

/** Today in Qatar as YYYY-MM-DD. */
export function qatarToday(now: Date = new Date()): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Qatar", year: "numeric", month: "2-digit", day: "2-digit" }).format(now);
}

/** "1.5000" bags left to send etc.: positive amounts only, as decimals. */
export function hasPositive(values: Record<string, string> | undefined): boolean {
  return Object.values(values ?? {}).some((v) => /^\d+(\.\d+)?$/.test(v) && Number(v) > 0);
}
