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
  const [details, setDetails] = useState(false);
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
        <Button variant="secondary" className="h-11 shrink-0" onClick={() => onChange({ customer: null, name: "", phone: "" })}>
          Switch to walk-in
        </Button>
      </div>
    );
  }
  const listed = search.length >= 2 && results.data;
  return (
    <div className="space-y-3">
      {/* Results float over what follows, so Pay never jumps while the list loads. */}
      <div className="relative">
        <Field label="Find customer account" htmlFor="pos-customer-search" hint="Walk-in customers pay retail prices">
          <Input
            id="pos-customer-search"
            autoComplete="off"
            className="h-11"
            placeholder="Name, code or phone"
            value={term}
            onChange={(e) => setTerm(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Escape" && term) {
                e.stopPropagation();
                setTerm("");
              }
            }}
          />
        </Field>
        {listed ? (
          <div className="absolute inset-x-0 top-full z-20 mt-1 rounded-md border border-border bg-surface shadow-lg">
            {results.data.results.length ? (
              <ul className="max-h-72 divide-y divide-border overflow-y-auto" aria-label="Customers">
                {results.data.results.slice(0, 6).map((c) => (
                  <li key={c.id}>
                    <button
                      type="button"
                      className="flex min-h-12 w-full items-center justify-between gap-3 px-3 py-2 text-left text-sm hover:bg-background"
                      onClick={() => {
                        onChange({ customer: c, name: "", phone: "" });
                        setTerm("");
                      }}
                    >
                      <span className="min-w-0 truncate">{c.name}</span>
                      <span className="shrink-0 font-mono text-xs text-muted">{c.code}</span>
                    </button>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="px-3 py-3 text-sm text-muted">No matching customer.</p>
            )}
          </div>
        ) : null}
      </div>
      {details || value.name || value.phone ? (
        <div className="grid grid-cols-2 gap-2">
          <Field label="Walk-in name" htmlFor="pos-walkin-name">
            <Input id="pos-walkin-name" className="h-11" value={value.name} onChange={(e) => onChange({ ...value, name: e.target.value })} />
          </Field>
          <Field label="Phone" htmlFor="pos-walkin-phone">
            <Input id="pos-walkin-phone" className="h-11" inputMode="tel" value={value.phone} onChange={(e) => onChange({ ...value, phone: e.target.value })} />
          </Field>
        </div>
      ) : (
        <Button variant="ghost" className="h-11 w-full justify-start px-2" onClick={() => setDetails(true)}>
          Add name or phone for the receipt
        </Button>
      )}
    </div>
  );
}
