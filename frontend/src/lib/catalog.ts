"use client";

import { useQuery } from "@tanstack/react-query";

import { api, type Paginated } from "./api";
import type { Brand, Branch, Category, CustomerGroup, PriceList, UnitOfMeasure } from "./types";

/** Lists that rarely change and are used by many forms. */
export function useUnits() {
  return useQuery({ queryKey: ["units"], queryFn: () => api<UnitOfMeasure[]>("/units/") });
}

export function useCategories() {
  return useQuery({ queryKey: ["categories"], queryFn: () => api<Category[]>("/categories/") });
}

export function useBrands() {
  return useQuery({ queryKey: ["brands"], queryFn: () => api<Brand[]>("/brands/") });
}

export function useCustomerGroups(enabled = true) {
  return useQuery({
    queryKey: ["customer-groups"],
    queryFn: () => api<CustomerGroup[]>("/customer-groups/"),
    enabled,
  });
}

export function useBranches(enabled = true) {
  return useQuery({
    queryKey: ["branches", "all"],
    queryFn: () => api<Paginated<Branch>>("/branches/").then((p) => p.results),
    enabled,
  });
}

export const PRODUCT_TYPES = [
  { value: "stocked", label: "Stocked item" },
  { value: "non_stocked", label: "Non-stocked item" },
  { value: "service", label: "Service" },
] as const;

export const PRICE_LIST_KINDS = [
  { value: "retail", label: "Retail" },
  { value: "wholesale", label: "Wholesale" },
  { value: "customer_group", label: "Customer group" },
  { value: "customer", label: "One customer" },
  { value: "promotion", label: "Promotion" },
] as const;

export const PRICE_SOURCES: Record<string, string> = {
  customer: "Customer price list",
  customer_group: "Customer group price list",
  retail: "Retail price list",
  wholesale: "Wholesale price list",
  promotion: "Promotion",
  reference_retail: "Product retail price",
  reference_wholesale: "Product wholesale price",
};

export function kindLabel(kind: string): string {
  return PRICE_LIST_KINDS.find((k) => k.value === kind)?.label ?? kind;
}

export function appliesTo(list: PriceList): string {
  const target = list.customer_name ?? list.customer_group_name ?? (list.kind === "promotion" ? "Everyone" : `${kindLabel(list.kind)} customers`);
  return list.branch_name ? `${target} · ${list.branch_name}` : `${target} · all branches`;
}

export function validity(list: PriceList): string {
  if (!list.valid_from && !list.valid_to) return "Always";
  return `${list.valid_from ?? "…"} to ${list.valid_to ?? "…"}`;
}
