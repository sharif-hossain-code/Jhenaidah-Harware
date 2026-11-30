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
  address: string;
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
