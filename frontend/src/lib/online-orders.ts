/** Staff view of online orders (ERP). The backend decides what each user may do. */

import type { CustomerOrder } from "./shop";

export type OnlineOrderRow = {
  id: string;
  number: string;
  status: string;
  status_label: string;
  payment_status: string;
  payment_status_label: string;
  fulfilment_status: string;
  fulfilment_status_label: string;
  fulfilment_method: "delivery" | "pickup";
  branch_code: string;
  warehouse_code: string;
  contact_name: string;
  contact_phone: string;
  total: string;
  currency: string;
  created_at: string;
};

export type StaffOnlineOrder = Omit<CustomerOrder, "key" | "payments" | "refunds" | "lines" | "deliveries"> & {
  id: string;
  branch: string;
  branch_code: string;
  warehouse_code: string;
  warehouse_id: string;
  warehouse_branch: string | null;
  account_email: string | null;
  customer_code: string | null;
  price_type: string;
  fulfilled_by: string | null;
  cancelled_by: string | null;
  cancel_reason: string;
  lines: (CustomerOrder["lines"][number] & {
    id: string;
    base_quantity: string;
    picked_quantity: string;
    delivered_quantity: string;
    allocations: unknown;
  })[];
  weight_kg: string;
  pick_lists: { id: string; number: string; status: string; status_label: string; created_at: string; picked_at: string | null }[];
  deliveries: {
    id: string;
    number: string;
    status: string;
    status_label: string;
    scheduled_date: string | null;
    slot: string | null;
    driver: string | null;
    vehicle: string | null;
    attempts: number;
    delivered_at: string | null;
  }[];
  /** Per order line id: picked and not yet on a delivery, in base units. */
  ready_to_ship: Record<string, string>;
  payments: {
    id: string;
    provider: string;
    provider_reference: string;
    status: string;
    amount: string;
    refunded_amount: string;
    applied_to_order: boolean;
    failure_reason: string;
    created_at: string;
    succeeded_at: string | null;
  }[];
  refunds: {
    id: string;
    status: string;
    amount: string;
    reason: string;
    provider_reference: string;
    failure_reason: string;
    requested_by: string;
    created_at: string;
    completed_at: string | null;
  }[];
  notifications: { kind: string; status: string; recipient: string; error: string }[];
};

export type StoreSettings = {
  is_open: boolean;
  pricing_branch: string;
  delivery_warehouse: string | null;
  pickup_warehouses: string[];
  delivery_fee: string;
  free_delivery_over: string | null;
  allow_guest_checkout: boolean;
  payment_timeout_minutes: number;
  contact_phone: string;
  contact_email: string;
};

/** Which staff actions fit the order's state (the backend checks again). */
export function staffActions(
  o: Pick<StaffOnlineOrder, "status" | "payment_status" | "fulfilment_status" | "fulfilment_method"> &
    Partial<Pick<StaffOnlineOrder, "lines" | "pick_lists" | "deliveries" | "ready_to_ship">>,
) {
  const open = o.status === "confirmed" && o.payment_status === "paid";
  const delivery = open && o.fulfilment_method === "delivery";
  const onTheRoad = (o.deliveries ?? []).some((d) => d.status === "out_for_delivery");
  return {
    ready: open && o.fulfilment_method === "pickup" && o.fulfilment_status === "unfulfilled",
    handOver: open && o.fulfilment_method === "pickup" && o.fulfilment_status === "ready_for_pickup",
    cancel: o.status === "pending_payment",
    pick:
      delivery &&
      (o.lines ?? []).some((l) => Number(l.picked_quantity) < Number(l.base_quantity)) &&
      !(o.pick_lists ?? []).some((p) => p.status === "open"),
    plan: delivery && Object.values(o.ready_to_ship ?? {}).some((v) => Number(v) > 0),
    refund:
      (o.payment_status === "paid" || o.payment_status === "refund_pending") &&
      o.fulfilment_status !== "fulfilled" &&
      o.fulfilment_status !== "partially_fulfilled" &&
      !onTheRoad,
  };
}
