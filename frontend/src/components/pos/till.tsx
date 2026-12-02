"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRef, useState } from "react";

import { Badge, Button, Card, EmptyState, ErrorNotice, Field, Input, Select } from "@/components/ui";
import { api, ApiError, type Paginated } from "@/lib/api";
import { addScanned, lineBody, lineProblem, newLine, stepQuantity, type CartLine, type CartUnit } from "@/lib/cart";
import { formatPrice } from "@/lib/decimal";
import { canInBranch } from "@/lib/permissions";
import type { Quote, RegisterSession, Sale } from "@/lib/pos";
import { useMe } from "@/lib/session";
import type { ProductDetail, Variant } from "@/lib/types";

import { CustomerPicker, type CustomerChoice } from "./customer-picker";
import { PaymentDialog } from "./payment-dialog";
import { CashDialog, CloseDialog } from "./register-dialogs";
import { ResumeDialog } from "./resume-dialog";
import { ReturnDialog } from "./return-dialog";

type Panel = "pay" | "resume" | "return" | "cash" | "close" | null;

async function unitsFor(productId: string, cache: Map<string, ProductDetail>): Promise<ProductDetail> {
  const hit = cache.get(productId);
  if (hit) return hit;
  const product = await api<ProductDetail>(`/products/${productId}/`);
  cache.set(productId, product);
  return product;
}

function sellUnits(product: ProductDetail): CartUnit[] {
  return [
    { id: product.base_unit, code: product.base_unit_code, factor: "1" },
    ...product.conversions.filter((c) => c.is_active && c.can_sell).map((c) => ({ id: c.unit, code: c.unit_code, factor: c.factor })),
  ];
}

/** The selling screen for the caller's open register session. */
export function Till({ session }: { session: RegisterSession }) {
  const { data: me } = useMe();
  const client = useQueryClient();
  const products = useRef(new Map<string, ProductDetail>());
  const scanRef = useRef<HTMLInputElement>(null);
  const [code, setCode] = useState("");
  const [lines, setLines] = useState<CartLine[]>([]);
  const [customer, setCustomer] = useState<CustomerChoice>({ customer: null, name: "", phone: "" });
  const [resumed, setResumed] = useState<string | null>(null);
  const [panel, setPanel] = useState<Panel>(null);
  const [done, setDone] = useState<Sale | null>(null);
  const [matches, setMatches] = useState<Variant[] | null>(null);
  const branch = session.branch;

  async function addVariant(variant: Variant, scannedUnit?: string | null) {
    const product = await unitsFor(variant.product, products.current);
    const units = sellUnits(product);
    const unit = units.find((u) => u.code === scannedUnit) ?? units[0];
    setLines((ls) =>
      addScanned(ls, newLine({ variant: variant.id, sku: variant.sku, name: variant.display_name, tracking: product.tracking ?? "none", units, unit: unit.id })),
    );
    setDone(null);
  }

  const scan = useMutation({
    mutationFn: async (value: string) => {
      setMatches(null);
      try {
        const variant = await api<Variant>("/variants/lookup/", { params: { code: value } });
        await addVariant(variant, variant.scanned_unit);
        return true;
      } catch (error) {
        if (!(error instanceof ApiError) || error.status !== 404) throw error;
        // Not a barcode or SKU: search by name instead.
        const found = await api<Paginated<Variant>>("/variants/", { params: { search: value, is_active: "true" } });
        if (found.results.length === 1) {
          await addVariant(found.results[0]);
          return true;
        }
        setMatches(found.results.slice(0, 8));
        if (!found.results.length) throw new Error(`Nothing found for “${value}”.`);
        return false;
      }
    },
    onSuccess: (added) => {
      if (added) setCode("");
      scanRef.current?.focus();
    },
  });

  const problems = lines.map(lineProblem);
  const valid = lines.length > 0 && problems.every((p) => p === null);
  const body = { session: session.id, customer: customer.customer?.id ?? null, lines: lines.map(lineBody) };
  const quote = useQuery({
    queryKey: ["pos-quote", body],
    queryFn: () => api<Quote>("/sales/quote/", { method: "POST", body }),
    enabled: valid,
    placeholderData: keepPreviousData,
    retry: false,
  });

  const suspend = useMutation({
    mutationFn: () =>
      api<Sale>("/sales/suspend/", {
        method: "POST",
        body: { session: session.id, customer: customer.customer?.id ?? null, customer_name: customer.name, lines: lines.map(lineBody) },
      }),
    onSuccess: () => {
      clear();
      client.invalidateQueries({ queryKey: ["suspended-sales"] });
    },
  });

  function clear() {
    setLines([]);
    setCustomer({ customer: null, name: "", phone: "" });
    setResumed(null);
    setMatches(null);
    scanRef.current?.focus();
  }

  function update(key: number, patch: Partial<CartLine>) {
    setLines((ls) => ls.map((l) => (l.key === key ? { ...l, ...patch } : l)));
  }

  async function resume(sale: Sale) {
    const restored: CartLine[] = [];
    for (const l of sale.lines) {
      const variant = await api<Variant>(`/variants/${l.variant}/`);
      const product = await unitsFor(variant.product, products.current);
      restored.push(
        newLine({ variant: l.variant, sku: l.sku, name: variant.display_name, tracking: l.tracking, units: sellUnits(product), unit: l.unit, quantity: l.quantity.replace(/\.?0+$/, "") || "0", serials: l.serials.join(" ") }),
      );
    }
    setLines(restored);
    setCustomer({ customer: sale.customer ? { id: sale.customer, name: sale.customer_name, code: sale.customer_code ?? "" } : null, name: sale.customer ? "" : sale.customer_name, phone: "" });
    setResumed(sale.id);
    setPanel(null);
  }

  const q = quote.data;
  const quoteFor = (l: CartLine, index: number) => (valid && q && q.lines.length === lines.length ? q.lines[index] : undefined);

  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-4 lg:grid-cols-[minmax(0,1fr)_360px]">
      <div className="space-y-4">
        <Card>
          <form
            className="flex items-end gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              if (code.trim()) scan.mutate(code.trim());
            }}
          >
            <div className="flex-1">
              <Field label="Scan or type barcode, SKU or name" htmlFor="pos-scan">
                <Input id="pos-scan" ref={scanRef} autoFocus autoComplete="off" className="h-12 font-mono text-base" value={code} onChange={(e) => setCode(e.target.value)} />
              </Field>
            </div>
            <Button type="submit" className="h-12 px-5" disabled={!code.trim() || scan.isPending}>
              Add
            </Button>
          </form>
          <div className="mt-2">
            <ErrorNotice error={scan.error} />
          </div>
          {matches && matches.length > 1 ? (
            <ul className="mt-2 divide-y divide-border rounded-md border border-border" aria-label="Search results">
              {matches.map((v) => (
                <li key={v.id}>
                  <button
                    type="button"
                    className="flex w-full justify-between gap-3 px-3 py-3 text-left text-sm hover:bg-background"
                    onClick={() => {
                      void addVariant(v);
                      setMatches(null);
                      setCode("");
                    }}
                  >
                    <span>{v.display_name}</span>
                    <span className="font-mono text-xs text-muted">{v.sku}</span>
                  </button>
                </li>
              ))}
            </ul>
          ) : null}
        </Card>

        {done ? (
          <Card>
            <div className="space-y-3 text-center" role="status">
              <p className="text-sm text-muted">Sale complete</p>
              <p className="text-2xl font-bold text-navy" data-testid="sale-number">
                {done.number}
              </p>
              <p>
                Total {done.total} {done.currency}
                {done.change_given !== "0.00" ? (
                  <>
                    {" "}
                    · Change <span className="font-semibold" data-testid="change-due">{done.change_given}</span>
                  </>
                ) : null}
              </p>
              <div className="flex justify-center gap-2">
                <Link href={`/pos/receipts/${done.id}`} className="rounded-md bg-blue px-4 py-2 text-sm font-medium text-white hover:bg-navy">
                  Print receipt
                </Link>
                <Button variant="secondary" onClick={() => setDone(null)}>
                  New sale
                </Button>
              </div>
            </div>
          </Card>
        ) : null}

        <Card title={resumed ? "Cart (resumed sale)" : "Cart"}>
          {lines.length === 0 ? (
            <EmptyState>Scan an item to start a sale.</EmptyState>
          ) : (
            <ul className="divide-y divide-border" aria-label="Cart">
              {lines.map((l, i) => {
                const priced = quoteFor(l, i);
                return (
                  <li key={l.key} className="grid gap-2 py-3 sm:grid-cols-[minmax(0,1fr)_auto]" aria-label={l.sku}>
                    <div className="min-w-0">
                      <p className="font-medium">{l.name}</p>
                      <p className="font-mono text-xs text-muted">{l.sku}</p>
                      {priced ? (
                        <p className="text-sm">
                          {formatPrice(priced.unit_price)} / {priced.unit_code}
                          {priced.discount_amount !== "0.00" ? <span className="text-muted"> (was {formatPrice(priced.resolved_unit_price)})</span> : null}
                          {priced.needs_approval ? <Badge tone="info">Needs manager approval</Badge> : null}
                        </p>
                      ) : null}
                      {problems[i] ? <p className="text-sm text-danger">{problems[i]}</p> : null}
                    </div>
                    <div className="flex flex-wrap items-end gap-2">
                      <div className="flex items-end">
                        <Button type="button" variant="secondary" className="h-10 w-10" aria-label={`One less ${l.sku}`} onClick={() => update(l.key, { quantity: stepQuantity(l.quantity, -1) })}>
                          −
                        </Button>
                        <label className="sr-only" htmlFor={`qty-${l.key}`}>
                          Quantity of {l.sku}
                        </label>
                        <Input id={`qty-${l.key}`} inputMode="decimal" className="h-10 w-20 text-center" value={l.quantity} onChange={(e) => update(l.key, { quantity: e.target.value })} />
                        <Button type="button" variant="secondary" className="h-10 w-10" aria-label={`One more ${l.sku}`} onClick={() => update(l.key, { quantity: stepQuantity(l.quantity, 1) })}>
                          +
                        </Button>
                      </div>
                      {l.units.length > 1 ? (
                        <div className="w-24">
                          <label className="sr-only" htmlFor={`unit-${l.key}`}>
                            Unit of {l.sku}
                          </label>
                          <Select id={`unit-${l.key}`} className="h-10" value={l.unit} onChange={(e) => update(l.key, { unit: e.target.value })}>
                            {l.units.map((u) => (
                              <option key={u.id} value={u.id}>
                                {u.code}
                              </option>
                            ))}
                          </Select>
                        </div>
                      ) : (
                        <span className="pb-2 text-sm text-muted">{l.units[0]?.code}</span>
                      )}
                      <div className="w-20">
                        <label className="sr-only" htmlFor={`disc-${l.key}`}>
                          Discount % for {l.sku}
                        </label>
                        <Input id={`disc-${l.key}`} inputMode="decimal" placeholder="Disc %" className="h-10" value={l.discount} onChange={(e) => update(l.key, { discount: e.target.value })} />
                      </div>
                      <p className="w-24 pb-2 text-right font-semibold" data-testid={`line-total-${l.sku}`}>
                        {priced?.line_total ?? "…"}
                      </p>
                      <Button type="button" variant="ghost" className="h-10" aria-label={`Remove ${l.sku}`} onClick={() => setLines((ls) => ls.filter((x) => x.key !== l.key))}>
                        ✕
                      </Button>
                    </div>
                    {l.tracking === "serial" ? (
                      <div className="sm:col-span-2">
                        <Field label={`Serial numbers for ${l.sku}`} htmlFor={`serials-${l.key}`} hint="Scan each unit; separate with spaces">
                          <Input id={`serials-${l.key}`} className="font-mono" value={l.serials} onChange={(e) => update(l.key, { serials: e.target.value })} />
                        </Field>
                      </div>
                    ) : null}
                  </li>
                );
              })}
            </ul>
          )}
          {quote.error && valid ? (
            <div className="mt-3">
              <ErrorNotice error={quote.error} />
            </div>
          ) : null}
        </Card>
      </div>

      <div className="space-y-4">
        <Card title="Customer">
          <CustomerPicker value={customer} onChange={setCustomer} />
        </Card>
        <Card>
          <dl className="grid grid-cols-[1fr_auto] gap-y-1 text-sm">
            <dt>Subtotal</dt>
            <dd className="text-right">{valid && q ? q.subtotal : "—"}</dd>
            <dt>Discount</dt>
            <dd className="text-right">{valid && q ? `−${q.discount_total}` : "—"}</dd>
            <dt className="pt-2 text-lg font-bold">Total</dt>
            <dd className="pt-2 text-right text-2xl font-bold text-navy" data-testid="cart-total">
              {valid && q ? q.total : "0.00"}
            </dd>
          </dl>
          <div className="mt-4 grid gap-2">
            <Button className="h-14 text-lg" disabled={!valid || !q || quote.isFetching || Boolean(quote.error)} onClick={() => setPanel("pay")}>
              Pay
            </Button>
            <div className="grid grid-cols-2 gap-2">
              <Button variant="secondary" className="h-11" disabled={!valid || suspend.isPending} onClick={() => suspend.mutate()}>
                Suspend
              </Button>
              <Button variant="secondary" className="h-11" disabled={!lines.length} onClick={clear}>
                Clear
              </Button>
            </div>
            <ErrorNotice error={suspend.error} />
          </div>
        </Card>
        <Card title="Register">
          <p className="text-sm">
            <span className="font-medium">{session.register_code}</span> · {session.register_name} · {session.number}
          </p>
          <p className="text-xs text-muted">Selling from {session.warehouse_code}</p>
          <div className="mt-3 grid grid-cols-2 gap-2">
            <Button variant="secondary" className="h-11" onClick={() => setPanel("resume")}>
              Resume sale
            </Button>
            <Button variant="secondary" className="h-11" onClick={() => setPanel("return")}>
              Return
            </Button>
            <Button variant="secondary" className="h-11" onClick={() => setPanel("cash")}>
              Cash in / out
            </Button>
            <Button variant="secondary" className="h-11" onClick={() => setPanel("close")}>
              Close register
            </Button>
          </div>
        </Card>
      </div>

      {panel === "pay" && q ? (
        <PaymentDialog
          session={session}
          quote={q}
          body={{ ...body, customer_name: customer.name, customer_phone: customer.phone, ...(resumed ? { suspended_sale: resumed } : {}) }}
          canDiscount={canInBranch(me, "sales.discount", branch)}
          canOverrideCredit={canInBranch(me, "customers.credit_override", branch)}
          onClose={() => setPanel(null)}
          onDone={(sale) => {
            setPanel(null);
            setDone(sale);
            clear();
            client.invalidateQueries({ queryKey: ["stock-levels"] });
          }}
        />
      ) : null}
      {panel === "resume" ? <ResumeDialog session={session} onResume={resume} onClose={() => setPanel(null)} /> : null}
      {panel === "return" ? <ReturnDialog session={session} onClose={() => setPanel(null)} /> : null}
      {panel === "cash" ? <CashDialog session={session} onClose={() => setPanel(null)} /> : null}
      {panel === "close" ? <CloseDialog session={session} onClose={() => setPanel(null)} /> : null}
    </div>
  );
}
