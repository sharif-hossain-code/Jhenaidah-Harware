"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { Button, Field, Input } from "@/components/ui";
import { api, type Paginated } from "@/lib/api";
import type { Customer } from "@/lib/types";

export type CustomerChoice = {
  customer: Pick<Customer, "id" | "code" | "name"> & { effective_price_type?: string } | null;
  /** Walk-in details (optional), printed on the receipt. */
  name: string;
  phone: string;
};

/** Walk-in by default (retail prices). Choosing an account applies its prices. */
export function CustomerPicker({ value, onChange }: { value: CustomerChoice; onChange: (v: CustomerChoice) => void }) {
  const [term, setTerm] = useState("");
  const search = term.trim();
  const results = useQuery({
    queryKey: ["customers", "pos", search],
    queryFn: () => api<Paginated<Customer>>("/customers/", { params: { search, is_active: "true" } }),
    enabled: search.length >= 2,
  });

  if (value.customer) {
    return (
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="font-medium" data-testid="pos-customer">
            {value.customer.name}
          </p>
          <p className="text-xs text-muted">
            {value.customer.code}
            {value.customer.effective_price_type ? ` · ${value.customer.effective_price_type} prices` : ""}
          </p>
        </div>
        <Button variant="ghost" onClick={() => onChange({ customer: null, name: "", phone: "" })}>
          Walk-in
        </Button>
      </div>
    );
  }
  return (
    <div className="space-y-3">
      <Field label="Find customer account" htmlFor="pos-customer-search" hint="Walk-in customers pay retail prices">
        <Input id="pos-customer-search" autoComplete="off" placeholder="Name, code or phone" value={term} onChange={(e) => setTerm(e.target.value)} />
      </Field>
      {results.data?.results.length ? (
        <ul className="divide-y divide-border rounded-md border border-border" aria-label="Customers">
          {results.data.results.slice(0, 6).map((c) => (
            <li key={c.id}>
              <button
                type="button"
                className="flex w-full justify-between gap-3 px-3 py-2.5 text-left text-sm hover:bg-background"
                onClick={() => {
                  onChange({ customer: c, name: "", phone: "" });
                  setTerm("");
                }}
              >
                <span>{c.name}</span>
                <span className="font-mono text-xs text-muted">{c.code}</span>
              </button>
            </li>
          ))}
        </ul>
      ) : search.length >= 2 && results.data ? (
        <p className="text-sm text-muted">No matching customer.</p>
      ) : null}
      <div className="grid grid-cols-2 gap-2">
        <Field label="Walk-in name" htmlFor="pos-walkin-name">
          <Input id="pos-walkin-name" value={value.name} onChange={(e) => onChange({ ...value, name: e.target.value })} />
        </Field>
        <Field label="Phone" htmlFor="pos-walkin-phone">
          <Input id="pos-walkin-phone" inputMode="tel" value={value.phone} onChange={(e) => onChange({ ...value, phone: e.target.value })} />
        </Field>
      </div>
    </div>
  );
}
