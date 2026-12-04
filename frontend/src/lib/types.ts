export type ScopeGrant = { id: string; code: string; name: string; permissions: string[] };

export type Me = {
  id: string;
  username: string;
  first_name: string;
  last_name: string;
  email: string;
  preferred_language: "en" | "ar";
  organization: { id: string; name: string; currency: string; time_zone: string } | null;
  permissions: { organization: string[]; branches: ScopeGrant[]; warehouses: ScopeGrant[] };
};

export type Branch = {
  id: string;
  code: string;
  name: string;
  name_ar: string;
  phone: string;
  email: string;
  address: string;
  address_ar: string;
  receipt_footer: string;
  receipt_footer_ar: string;
  is_active: boolean;
};

export type Warehouse = {
  id: string;
  code: string;
  name: string;
  name_ar: string;
  branch: string | null;
  address: string;
  is_active: boolean;
};

export type StockLocation = { id: string; warehouse: string; code: string; name: string; is_active: boolean };

export type Permission = { code: string; module: string; description: string };

export type Role = {
  id: string;
  name: string;
  description: string;
  is_system: boolean;
  permissions: string[];
  assignment_count: number;
};

export type StaffUser = {
  id: string;
  username: string;
  first_name: string;
  last_name: string;
  email: string;
  phone: string;
  preferred_language: "en" | "ar";
  is_active: boolean;
  last_login: string | null;
  date_joined: string;
};

export type RoleAssignment = {
  id: string;
  role: string;
  role_name: string;
  scope_type: "organization" | "branch" | "warehouse";
  branch: string | null;
  branch_name: string | null;
  warehouse: string | null;
  warehouse_name: string | null;
  created_at: string;
};

export type AuditEvent = {
  id: string;
  occurred_at: string;
  action: string;
  actor: string | null;
  actor_label: string;
  entity_type: string;
  entity_id: string;
  branch: string | null;
  request_id: string;
  ip_address: string | null;
  metadata: Record<string, unknown>;
};

// --- Catalogue (Phase 2) ---------------------------------------------------
// Prices and quantities are decimal strings, never numbers.

export type Category = {
  id: string;
  parent: string | null;
  name: string;
  name_ar: string;
  slug: string;
  sort_order: number;
  is_active: boolean;
  path: string;
};

export type Brand = { id: string; name: string; name_ar: string; is_active: boolean };

export type UnitOfMeasure = {
  id: string;
  code: string;
  name: string;
  name_ar: string;
  dimension: "count" | "length" | "area" | "volume" | "weight";
  decimal_places: number;
  is_active: boolean;
};

export type BarcodeRecord = { id: string; variant: string; code: string; unit: string | null; unit_code: string | null };

export type Variant = {
  id: string;
  product: string;
  sku: string;
  display_name: string;
  attributes: Record<string, string>;
  weight_kg: string | null;
  length_cm: string | null;
  width_cm: string | null;
  height_cm: string | null;
  purchase_price?: string | null;
  standard_cost?: string | null;
  retail_price: string | null;
  wholesale_price: string | null;
  minimum_price: string | null;
  is_active: boolean;
  barcodes: BarcodeRecord[];
  scanned_unit?: string | null;
};

export type UnitConversion = {
  id: string;
  product: string;
  unit: string;
  unit_code: string;
  factor: string;
  base_unit_code: string;
  description: string;
  can_sell: boolean;
  can_purchase: boolean;
  is_active: boolean;
};

export type Specification = {
  id: string;
  product: string;
  name: string;
  name_ar: string;
  value: string;
  value_ar: string;
  sort_order: number;
};

export type ProductMedia = {
  id: string;
  product: string;
  kind: "image" | "document";
  url: string;
  title: string;
  alt_text: string;
  sort_order: number;
};

export type ProductType = "stocked" | "non_stocked" | "service";

export type Product = {
  id: string;
  name: string;
  name_ar: string;
  description: string;
  description_ar: string;
  category: string | null;
  category_name: string | null;
  brand: string | null;
  brand_name: string | null;
  product_type: ProductType;
  base_unit: string;
  base_unit_code: string;
  warranty_months: number;
  tracking?: "none" | "lot" | "serial";
  is_active: boolean;
  sell_online: boolean;
  slug: string;
  variants: Variant[];
};

export type ProductDetail = Product & {
  category_path: string | null;
  conversions: UnitConversion[];
  specifications: Specification[];
  media: ProductMedia[];
};

export type ImportReport = {
  dry_run: boolean;
  saved: boolean;
  rows: number;
  created_products: number;
  created_variants: number;
  updated_variants: number;
  errors: { row: number; column: string; message: string }[];
};

// --- Customers, suppliers and pricing ---------------------------------------

export type PriceType = "retail" | "wholesale";

export type CustomerGroup = { id: string; code: string; name: string; price_type: PriceType };

export type Customer = {
  id: string;
  code: string;
  name: string;
  name_ar: string;
  customer_type: "retail" | "wholesale" | "contractor" | "construction" | "corporate";
  group: string | null;
  group_name: string | null;
  price_type: PriceType | "";
  effective_price_type: PriceType;
  phone: string;
  email: string;
  is_active: boolean;
  commercial_registration?: string;
  tax_number?: string;
  notes?: string;
  payment_terms_days?: number;
  credit_limit?: string;
  credit_hold?: boolean;
  credit_hold_reason?: string;
};

export type Supplier = {
  id: string;
  code: string;
  name: string;
  name_ar: string;
  currency: string;
  phone?: string;
  email?: string;
  address?: string;
  tax_number?: string;
  payment_terms_days?: number;
  notes?: string;
  is_active: boolean;
};

export type SupplierContact = {
  id: string;
  supplier: string;
  name: string;
  role: string;
  phone: string;
  email: string;
  is_primary: boolean;
};

export type SupplierProduct = {
  id: string;
  supplier: string;
  supplier_name: string;
  variant: string;
  sku: string;
  supplier_sku: string;
  purchase_unit: string | null;
  purchase_unit_code: string | null;
  purchase_unit_factor: string;
  last_cost: string | null;
  currency: string;
  lead_time_days: number | null;
  is_preferred: boolean;
};

export type PriceListKind = "retail" | "wholesale" | "customer_group" | "customer" | "promotion";

export type PriceList = {
  id: string;
  code: string;
  name: string;
  kind: PriceListKind;
  currency: string;
  branch: string | null;
  branch_name: string | null;
  customer_group: string | null;
  customer_group_name: string | null;
  customer: string | null;
  customer_name: string | null;
  priority: number;
  valid_from: string | null;
  valid_to: string | null;
  is_active: boolean;
  line_count: number;
};

export type PriceListLine = {
  id: string;
  price_list: string;
  variant: string;
  sku: string;
  product_name: string;
  unit: string;
  unit_code: string;
  min_quantity: string;
  price: string;
};

export type PriceQuote = {
  variant_id: string;
  sku: string;
  product_name: string;
  unit_id: string;
  unit_code: string;
  quantity: string;
  factor: string;
  base_quantity: string;
  currency: string;
  resolved_unit_price: string;
  unit_price: string;
  minimum_unit_price: string | null;
  line_total: string;
  source: string;
  price_list_id: string | null;
  price_list_code: string | null;
  price_list_line_id: string | null;
  quantity_break: string | null;
  overridden: boolean;
  price_date: string;
  customer_id: string | null;
  branch_id: string | null;
};
