/** Reports and dashboards (Phase 9). Every figure comes from the server. */

import { formatPrice } from "@/lib/decimal";

export type ReportInfo = { key: string; title: string; filters: string[] };

export type ReportResult = {
  key: string;
  title: string;
  date_from: string;
  date_to: string;
  filters: string[];
  columns: { key: string; label: string }[];
  rows: Record<string, string | number>[];
  totals: Record<string, string | number>;
};

export type Tile = {
  key: string;
  label: string;
  value: string | number;
  kind: "money" | "count" | "quantity" | "percent";
  report: string;
};

export type Dashboard = {
  key: string;
  title: string;
  date_from: string;
  date_to: string;
  tiles: Tile[];
  series: { label: string; value: string }[];
  breakdowns: { title: string; rows: { label: string; value: string }[] }[];
};

export const DASHBOARDS: {
  key: string;
  label: string;
  needs: string[];
  organizationWide?: boolean;
}[] = [
  { key: "sales", label: "Sales", needs: ["sales.view"] },
  {
    key: "stock",
    label: "Stock",
    needs: ["inventory.view", "products.view_cost"],
  },
  { key: "purchasing", label: "Purchasing", needs: ["purchasing.view"] },
  {
    key: "customers",
    label: "Customers",
    needs: ["customers.view"],
    organizationWide: true,
  },
  {
    key: "finance",
    label: "Finance",
    needs: ["accounting.view"],
    organizationWide: true,
  },
];

export type ReportFilters = Partial<
  Record<
    | "date_from"
    | "date_to"
    | "branch"
    | "warehouse"
    | "category"
    | "channel"
    | "days",
    string
  >
>;

/** Only the filters this report understands, and only those with a value. */
export function reportParams(
  filters: ReportFilters,
  allowed: string[],
): Record<string, string> {
  const out: Record<string, string> = {};
  for (const [k, v] of Object.entries(filters)) {
    if (v && allowed.includes(k)) out[k] = v;
  }
  return out;
}

export function tileText(t: Pick<Tile, "kind" | "value">): string {
  if (t.value === "" || t.value === null) return "—";
  if (t.kind === "money") return formatPrice(String(t.value));
  if (t.kind === "percent") return `${t.value} %`;
  return String(t.value);
}

/** Columns that hold amounts are right-aligned. */
export function isNumeric(value: string | number | undefined): boolean {
  return (
    typeof value === "number" ||
    (typeof value === "string" && /^-?\d+(\.\d+)?$/.test(value))
  );
}
