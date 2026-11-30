"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import { ItemPicker, type PickedItem } from "@/components/catalog/item-picker";
import { Badge, Button, Card, ErrorNotice, Field, Input, PageHeader, Select } from "@/components/ui";
import { api, type Paginated } from "@/lib/api";
import { PRICE_SOURCES, useBranches } from "@/lib/catalog";
import { formatPrice, formatQuantity, isDecimal } from "@/lib/decimal";
import { canAnywhere } from "@/lib/permissions";
import { useMe } from "@/lib/session";
import type { Customer, PriceQuote } from "@/lib/types";

/** Ask the backend what a line would cost. Nothing is saved; the browser does no price arithmetic. */
export default function PriceCheckPage() {
  const { data: me } = useMe();
  const [item, setItem] = useState<PickedItem | null>(null);
  const [form, setForm] = useState({ unit: "", quantity: "1", branch: "", customer: "", date: "", requested_unit_price: "" });
  const [customerSearch, setCustomerSearch] = useState("");
  const [invalid, setInvalid] = useState("");
  const canSeeCustomers = canAnywhere(me, "customers.view");
  // Branches the user may price for: the branch list when they can view it,
  // otherwise the branches their own role assignments name.
  const allBranches = useBranches(canAnywhere(me, "branches.view"));
  const branches = allBranches.data ?? me?.permissions.branches ?? [];
  const customers = useQuery({
    queryKey: ["customers", "search", customerSearch],
    queryFn: () => api<Paginated<Customer>>("/customers/", { params: { search: customerSearch, is_active: "true" } }),
    enabled: canSeeCustomers,
  });
  const quote = useMutation({
    mutationFn: () =>
      api<PriceQuote>("/pricing/quote/", {
        method: "POST",
        body: {
          variant: item?.variant.id,
          unit: form.unit || null,
          quantity: form.quantity,
          branch: form.branch || null,
          customer: form.customer || null,
          date: form.date || null,
          requested_unit_price: form.requested_unit_price || null,
        },
      }),
  });
  const set = (key: keyof typeof form) => (e: { target: { value: string } }) => setForm((f) => ({ ...f, [key]: e.target.value }));

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!item) return setInvalid("Find the item first.");
    if (!isDecimal(form.quantity)) return setInvalid("Enter a quantity like 12.5.");
    if (form.requested_unit_price && !isDecimal(form.requested_unit_price)) return setInvalid("Enter a price like 12.50.");
    setInvalid("");
    quote.mutate();
  }

  const q = quote.data;
  return (
    <>
      <PageHeader title="Price check" description="See the price the system will charge, and why. Manual prices are checked against your discount permission and the minimum price." />
      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="Line">
          <div className="space-y-4">
            <ItemPicker
              id="check-item"
              onPick={(picked) => {
                setItem(picked);
                quote.reset();
                setForm((f) => ({ ...f, unit: picked?.scannedUnitId ?? picked?.units[0]?.id ?? "" }));
              }}
            />
            <form onSubmit={submit} className="grid gap-4 sm:grid-cols-2" noValidate>
              <Field label="Quantity" htmlFor="check-qty">
                <Input id="check-qty" inputMode="decimal" value={form.quantity} onChange={set("quantity")} />
              </Field>
              <Field label="Unit" htmlFor="check-unit">
                <Select id="check-unit" value={form.unit} onChange={set("unit")} disabled={!item}>
                  {item?.units.map((u) => (
                    <option key={u.id} value={u.id}>
                      {u.code}
                      {u.factor !== "1" ? ` (${formatQuantity(u.factor)} ${item.product.base_unit_code})` : ""}
                    </option>
                  ))}
                </Select>
              </Field>
              <Field label="Branch" htmlFor="check-branch">
                <Select id="check-branch" value={form.branch} onChange={set("branch")}>
                  <option value="">None (organization prices)</option>
                  {branches.map((b) => (
                    <option key={b.id} value={b.id}>
                      {b.code} · {b.name}
                    </option>
                  ))}
                </Select>
              </Field>
              <Field label="Date" htmlFor="check-date" hint="Today if empty">
                <Input id="check-date" type="date" value={form.date} onChange={set("date")} />
              </Field>
              {canSeeCustomers ? (
                <div className="space-y-1 sm:col-span-2">
                  <Field label="Customer" htmlFor="check-customer">
                    <div className="grid gap-2 sm:grid-cols-2">
                      <Input aria-label="Search customers" placeholder="Search name or code" value={customerSearch} onChange={(e) => setCustomerSearch(e.target.value)} />
                      <Select id="check-customer" value={form.customer} onChange={set("customer")}>
                        <option value="">Walk-in (retail)</option>
                        {customers.data?.results.map((c) => (
                          <option key={c.id} value={c.id}>
                            {c.code} · {c.name}
                          </option>
                        ))}
                      </Select>
                    </div>
                  </Field>
                </div>
              ) : null}
              <Field label="Manual unit price (optional)" htmlFor="check-manual" hint="Needs discount permission in the branch">
                <Input id="check-manual" inputMode="decimal" value={form.requested_unit_price} onChange={set("requested_unit_price")} />
              </Field>
              <div className="flex items-end justify-end">
                <Button type="submit" disabled={quote.isPending}>
                  Get price
                </Button>
              </div>
              <div className="sm:col-span-2">
                {invalid ? (
                  <p className="text-sm text-danger" role="alert">
                    {invalid}
                  </p>
                ) : null}
                <ErrorNotice error={quote.error} />
              </div>
            </form>
          </div>
        </Card>
        <Card title="Result">
          {q ? (
            <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-2 text-sm" aria-live="polite">
              <dt className="text-muted">Item</dt>
              <dd>
                {q.product_name} <span className="font-mono text-xs text-muted">{q.sku}</span>
              </dd>
              <dt className="text-muted">Quantity</dt>
              <dd>
                {formatQuantity(q.quantity)} {q.unit_code}
                {q.factor !== "1.000000" ? ` = ${formatQuantity(q.base_quantity)} ${item?.product.base_unit_code ?? ""}` : ""}
              </dd>
              <dt className="text-muted">Unit price</dt>
              <dd className="text-lg font-semibold" data-testid="quote-unit-price">
                {formatPrice(q.unit_price)} {q.currency}
                {q.overridden ? (
                  <span className="ml-2">
                    <Badge tone="info">Manual (list {formatPrice(q.resolved_unit_price)})</Badge>
                  </span>
                ) : null}
              </dd>
              <dt className="text-muted">Line total</dt>
              <dd className="text-lg font-semibold" data-testid="quote-line-total">
                {formatPrice(q.line_total)} {q.currency}
              </dd>
              <dt className="text-muted">Source</dt>
              <dd>
                {PRICE_SOURCES[q.source] ?? q.source}
                {q.price_list_code ? ` (${q.price_list_code})` : ""}
              </dd>
              {q.quantity_break && q.quantity_break !== "0.0000" ? (
                <>
                  <dt className="text-muted">Quantity break</dt>
                  <dd>From {formatQuantity(q.quantity_break)}</dd>
                </>
              ) : null}
              <dt className="text-muted">Minimum price</dt>
              <dd>{q.minimum_unit_price ? `${formatPrice(q.minimum_unit_price)} ${q.currency}` : "None"}</dd>
              <dt className="text-muted">Price date</dt>
              <dd>{q.price_date}</dd>
            </dl>
          ) : (
            <p className="text-sm text-muted">Find an item and press Get price.</p>
          )}
        </Card>
      </div>
    </>
  );
}
