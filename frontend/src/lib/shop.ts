/**
 * Storefront data types and helpers. Every price, total and stock state comes from
 * the backend (`/api/v1/shop/…`); the browser only displays them and sends back the
 * total it showed (`expected_total`) so the server can refuse a stale checkout.
 */
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, ApiError } from "./api";
import { formatPrice, formatQuantity } from "./decimal";
import type { Lang, MessageKey, Translate } from "./i18n";

export type StockLabel = "in_stock" | "low_stock" | "out_of_stock";

export type ShopUnit = { id: string; code: string; name: string; name_ar: string; decimal_places: number };

export type ShopConfig = {
  name: string;
  name_ar: string;
  currency: string;
  is_open: boolean;
  allow_guest_checkout: boolean;
  delivery: boolean;
  delivery_fee: string;
  free_delivery_over: string | null;
  payment_timeout_minutes: number;
  delivery_zones: DeliveryZoneOption[];
  pickup_points: { id: string; name: string; name_ar: string; address: string; phone: string }[];
  contact_phone: string;
  contact_email: string;
  sandbox_payments: boolean;
};

export type ShopCategory = { slug: string; name: string; name_ar: string; parent: string | null; product_count: number };

export type Named = { slug: string; name: string; name_ar: string };

export type ProductCard = {
  slug: string;
  name: string;
  name_ar: string;
  brand: string | null;
  category: Named | null;
  image: { url: string; alt: string } | null;
  price: string | null;
  price_from: boolean;
  currency: string;
  unit: ShopUnit;
  stock: StockLabel;
  variant_count: number;
  created_at: string;
};

/** Recommended products, picked and priced by the server. */
export type Recommendations = { bought_together: ProductCard[]; similar: ProductCard[] };

export type ProductList = {
  count: number;
  page: number;
  page_size: number;
  results: ProductCard[];
  category: Named | null;
  /** Set when nothing matched the query as typed and a corrected spelling was searched instead. */
  corrected_query?: string | null;
  facets: {
    brands: { name: string; count: number }[];
    categories?: (Named & { count: number })[];
    price?: { min: string; max: string } | null;
  };
};

export type ProductDetail = ProductCard & {
  description: string;
  description_ar: string;
  warranty_months: number;
  breadcrumbs: Named[];
  specifications: { name: string; name_ar: string; value: string; value_ar: string }[];
  images: { url: string; alt: string }[];
  variants: {
    id: string;
    sku: string;
    attributes: Record<string, string>;
    stock: StockLabel;
    units: (ShopUnit & { factor: string; price: string })[];
  }[];
};

export type CartLineProblem = "" | "unavailable" | "invalid_unit" | "no_price" | "insufficient_stock";

export type Cart = {
  lines: {
    variant: string;
    unit: string | null;
    quantity: string;
    sku: string | null;
    slug: string | null;
    name: string | null;
    name_ar: string | null;
    image: { url: string; alt: string } | null;
    unit_info: ShopUnit | null;
    units: ShopUnit[];
    unit_price: string | null;
    line_total: string | null;
    stock: StockLabel | null;
    problem: CartLineProblem;
  }[];
  subtotal: string;
  delivery_fee: string | null;
  free_delivery_over: string | null;
  total: string | null;
  currency: string;
  weight_kg: string;
  problems: string[];
  item_count: number;
  signed_in: boolean;
};

/** An item from the account's paid online orders, priced today for that account. */
export type BuyAgainItem = Cart["lines"][number] & { last_ordered_at: string; times_ordered: number };

export type BuyAgainList = { results: BuyAgainItem[]; currency: string };

export type CartInputLine = { variant: string; unit: string | null; quantity: string };

export type ShopAccount = {
  id: string;
  email: string;
  name: string;
  phone: string;
  preferred_language: Lang;
  business_pricing: boolean;
};

export type CustomerOrder = {
  number: string;
  key: string;
  status: "pending_payment" | "confirmed" | "completed" | "cancelled" | "expired";
  status_label: string;
  payment_status: "unpaid" | "paid" | "refund_pending" | "refunded";
  payment_status_label: string;
  fulfilment_status: "unfulfilled" | "partially_fulfilled" | "ready_for_pickup" | "fulfilled" | "not_required";
  fulfilment_status_label: string;
  fulfilment_method: "delivery" | "pickup";
  warehouse: { name: string; name_ar: string; address: string; phone: string };
  contact_name: string;
  contact_email: string;
  contact_phone: string;
  delivery_address: Record<string, string>;
  note: string;
  language: Lang;
  currency: string;
  subtotal: string;
  delivery_fee: string;
  total: string;
  paid_total: string;
  refunded_total: string;
  lines: {
    line_no: number;
    sku: string;
    slug: string;
    name: string;
    name_ar: string;
    unit_code: string;
    unit_name_ar: string;
    quantity: string;
    unit_price: string;
    line_total: string;
  }[];
  payments: { status: "pending" | "succeeded" | "failed" | "cancelled"; amount: string; created_at: string; failure_reason: string }[];
  refunds: { status: "pending" | "succeeded" | "failed"; amount: string; created_at: string; completed_at: string | null }[];
  delivery_zone: { code: string; name: string; name_ar: string } | null;
  deliveries: CustomerDelivery[];
  can_pay: boolean;
  can_cancel: boolean;
  created_at: string;
  expires_at: string | null;
  confirmed_at: string | null;
  ready_at: string | null;
  fulfilled_at: string | null;
  cancelled_at: string | null;
};

export type CustomerDelivery = {
  number: string;
  status: "planned" | "scheduled" | "out_for_delivery" | "delivered" | "failed";
  status_label: string;
  scheduled_date: string | null;
  slot: "morning" | "afternoon" | "evening" | null;
  dispatched_at: string | null;
  delivered_at: string | null;
  failure_reason: string | null;
  recipient_name: string | null;
  driver_name: string | null;
  driver_phone: string | null;
  lines: { line_no: number; quantity: string; delivered_quantity: string }[];
};

export type DeliveryZoneOption = {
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
};

export type CheckoutResult = { order: CustomerOrder; checkout_url: string | null; payment_error: string | null };

/** "18.5000" → "QAR 18.50" (or "18.50 ر.ق" in Arabic). */
export function formatMoney(lang: Lang, amount: string | null | undefined, currency = "QAR"): string {
  const value = formatPrice(amount);
  if (value === "—") return value;
  if (lang === "ar") return `${value} ${currency === "QAR" ? "ر.ق" : currency}`;
  return `${currency} ${value}`;
}

export function unitName(lang: Lang, unit: { name: string; name_ar?: string; code: string } | null): string {
  if (!unit) return "";
  return lang === "ar" && unit.name_ar ? unit.name_ar : unit.name;
}

/** The cart as the server should store it, with one line changed (quantity "0" removes it). */
export function cartWith(cart: Cart | undefined, change: CartInputLine, mode: "add" | "set"): CartInputLine[] {
  const lines: CartInputLine[] = (cart?.lines ?? []).map((l) => ({ variant: l.variant, unit: l.unit, quantity: l.quantity }));
  const same = (l: CartInputLine) => l.variant === change.variant && (l.unit ?? null) === (change.unit ?? null);
  const existing = lines.find(same);
  if (mode === "add") {
    // The server adds repeated lines together, so a second line for the same item is fine.
    return [...lines, change];
  }
  if (!existing) return Number(change.quantity) > 0 ? [...lines, change] : lines;
  return lines.flatMap((l) => (same(l) ? (Number(change.quantity) > 0 ? [{ ...l, quantity: change.quantity }] : []) : [l]));
}

/** The cart with one line moved to another unit. */
export function cartWithUnit(cart: Cart, variant: string, fromUnit: string | null, toUnit: string): CartInputLine[] {
  return cart.lines.map((l) =>
    l.variant === variant && l.unit === fromUnit
      ? { variant: l.variant, unit: toUnit, quantity: l.quantity }
      : { variant: l.variant, unit: l.unit, quantity: l.quantity },
  );
}

export const CART_KEY = ["shop", "cart"] as const;
export const ACCOUNT_KEY = ["shop", "account"] as const;

export function useShopConfig() {
  return useQuery({ queryKey: ["shop", "config"], queryFn: () => api<ShopConfig>("/shop/config/"), staleTime: 300_000 });
}

export function useCart(params?: { method?: string; warehouse?: string; zone?: string }) {
  return useQuery({
    queryKey: [...CART_KEY, params ?? {}],
    queryFn: () => api<Cart>("/shop/cart/", { params }),
    staleTime: 0,
    // Switching delivery zone or pickup keeps the last quote on screen (dimmed) until the new one arrives.
    placeholderData: keepPreviousData,
  });
}

export function useShopAccount() {
  return useQuery({
    queryKey: ACCOUNT_KEY,
    // 204 (signed out) comes back as undefined.
    queryFn: async () => (await api<ShopAccount | undefined>("/shop/account/")) ?? null,
  });
}

/** Save the cart and refresh every view of it. */
export function useSaveCart() {
  const client = useQueryClient();
  return async (lines: CartInputLine[]) => {
    const cart = await api<Cart>("/shop/cart/", { method: "PUT", body: { lines } });
    client.setQueryData([...CART_KEY, {}], cart);
    await client.invalidateQueries({ queryKey: CART_KEY });
    return cart;
  };
}

const ERROR_KEYS: Record<string, MessageKey> = {
  invalid_login: "error.invalid_login",
  price_changed: "error.price_changed",
  cart_problem: "error.cart_problem",
  empty_cart: "error.empty_cart",
  store_closed: "error.store_closed",
  sign_in_required: "error.sign_in_required",
  address_required: "error.address_required",
  pickup_required: "error.pickup_required",
  delivery_unavailable: "error.delivery_unavailable",
  not_payable: "error.not_payable",
  insufficient_stock: "error.insufficient_stock",
  throttled: "error.throttled",
  not_found: "error.not_found",
  zone_required: "error.zone_required",
  invalid_lines: "error.invalid_lines",
  too_many_lines: "error.too_many_lines",
};

/** The reader's-language message for an API error; field errors stay as the server wrote them. */
export function shopErrorMessage(t: Translate, error: unknown): string {
  if (error instanceof ApiError) {
    const key = ERROR_KEYS[error.body.code];
    if (key) return t(key);
    if (error.status === 429) return t("error.throttled");
    return error.describe();
  }
  return t("common.error");
}

export function quantityStep(decimalPlaces: number): string {
  return decimalPlaces > 0 ? (1 / 10 ** decimalPlaces).toFixed(decimalPlaces) : "1";
}

export { formatQuantity };
