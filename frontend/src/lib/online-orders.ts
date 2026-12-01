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

export type StaffOnlineOrder = Omit<CustomerOrder, "key" | "payments" | "refunds" | "lines"> & {
  id: string;
  branch: string;
  branch_code: string;
  warehouse_code: string;
  account_email: string | null;
  customer_code: string | null;
  price_type: string;
  fulfilled_by: string | null;
  cancelled_by: string | null;
  cancel_reason: string;
  lines: (CustomerOrder["lines"][number] & { base_quantity: string; allocations: unknown })[];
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
export function staffActions(o: Pick<StaffOnlineOrder, "status" | "payment_status" | "fulfilment_status" | "fulfilment_method">) {
  const open = o.status === "confirmed" && o.payment_status === "paid";
  return {
    ready: open && o.fulfilment_method === "pickup" && o.fulfilment_status === "unfulfilled",
    handOver: open && o.fulfilment_method === "pickup" && o.fulfilment_status === "ready_for_pickup",
    cancel: o.status === "pending_payment",
    refund: (o.payment_status === "paid" || o.payment_status === "refund_pending") && o.fulfilment_status !== "fulfilled",
  };
}
