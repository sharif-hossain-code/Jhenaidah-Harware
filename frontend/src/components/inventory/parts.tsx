"use client";

import Link from "next/link";
import type { ReactNode } from "react";

import { Badge, Field, Select } from "@/components/ui";
import { formatQuantity } from "@/lib/decimal";
import { statusTone, useBalances, useTransferDestinations, useWarehouses, type StockBalance } from "@/lib/inventory";

export function StatusBadge({ status, label, main = false }: { status: string; label: string; main?: boolean }) {
  const badge = <Badge tone={statusTone(status)}>{label}</Badge>;
  // The document's own status in a page header, for tests and assistive tech.
  return main ? <span data-testid="document-status">{badge}</span> : badge;
}

export function BackLink({ href, children }: { href: string; children: ReactNode }) {
  return (
    <p className="mb-2 text-sm">
      <Link href={href} className="text-blue hover:underline">
        ← {children}
      </Link>
    </p>
  );
}

/** Warehouses the user can see. `filter` lists only those where they hold a permission (UI hint). */
export function WarehouseSelect({
  id,
  label,
  value,
  onChange,
  allowAll = false,
  only,
  destinations = false,
}: {
  id: string;
  label: string;
  value: string;
  onChange: (value: string) => void;
  allowAll?: boolean;
  only?: (warehouseId: string) => boolean;
  /** List every warehouse a transfer can go to instead of the ones the user can see. */
  destinations?: boolean;
}) {
  const visible = useWarehouses();
  const all = useTransferDestinations(destinations);
  const warehouses = destinations ? all : visible;
  const options = (warehouses.data ?? []).filter((w) => !only || only(w.id));
  return (
    <Field label={label} htmlFor={id}>
      <Select id={id} value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">{allowAll ? "All warehouses" : "Choose…"}</option>
        {options.map((w) => (
          <option key={w.id} value={w.id}>
            {w.code} · {w.name}
          </option>
        ))}
      </Select>
    </Field>
  );
}

/** Choose where to take an item from: each location (and lot) holding it, with what is available. */
export function SourceSelect({
  id,
  variant,
  warehouse,
  value,
  onChange,
}: {
  id: string;
  variant: string;
  warehouse: string;
  value: string;
  onChange: (balance: StockBalance | null) => void;
}) {
  const balances = useBalances(variant, warehouse);
  const rows = (balances.data ?? []).filter((b) => Number(b.on_hand) > 0 || Number(b.damaged) > 0);
  return (
    <Field label="From location" htmlFor={id}>
      <Select
        id={id}
        value={value}
        disabled={!variant || !warehouse}
        onChange={(e) => onChange(rows.find((b) => String(b.id) === e.target.value) ?? null)}
      >
        <option value="">{rows.length ? "Choose…" : "No stock here"}</option>
        {rows.map((b) => (
          <option key={b.id} value={b.id}>
            {b.location_code}
            {b.lot_number ? ` · lot ${b.lot_number}` : ""} · {formatQuantity(b.available)} {b.unit} available
            {Number(b.damaged) > 0 ? ` · ${formatQuantity(b.damaged)} damaged` : ""}
          </option>
        ))}
      </Select>
    </Field>
  );
}

/** Small key/value list for document headers. */
export function Facts({ items }: { items: [string, ReactNode][] }) {
  return (
    <dl className="mb-6 grid gap-x-6 gap-y-2 text-sm sm:grid-cols-2 lg:grid-cols-4">
      {items.map(([k, v]) => (
        <div key={k} className="min-w-0">
          <dt className="text-xs uppercase tracking-wide text-muted">{k}</dt>
          <dd className="truncate">{v ?? "—"}</dd>
        </div>
      ))}
    </dl>
  );
}
