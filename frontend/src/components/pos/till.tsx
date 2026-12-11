"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useEffectEvent, useRef, useState } from "react";

import { Badge, Button, Card, ErrorNotice, Field, Input, Select } from "@/components/ui";
import { api, ApiError, type Paginated } from "@/lib/api";
import { addScanned, findRepeat, lineBody, lineProblem, lineWarning, newLine, stepQuantity, type CartLine, type CartUnit } from "@/lib/cart";
import { formatPrice, groupDigits } from "@/lib/decimal";
import { canInBranch } from "@/lib/permissions";
import type { Quote, QuoteLine, RegisterSession, Sale } from "@/lib/pos";
import { ScanDetector, SCAN_GAP_MS } from "@/lib/scanner";
import { useMe } from "@/lib/session";
import type { ProductDetail, Variant } from "@/lib/types";

import { CustomerPicker, type CustomerChoice } from "./customer-picker";
import { CloseIcon, MinusIcon, PlusIcon } from "./icons";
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

type TextField = HTMLInputElement | HTMLTextAreaElement;

/** The focused element if it takes typed text, else null. */
function textField(target: EventTarget | null): TextField | null {
  if (target instanceof HTMLTextAreaElement) return target;
  if (target instanceof HTMLInputElement && ["text", "search", "tel", "email", "number", "url", ""].includes(target.type)) return target;
  return null;
}

/** Set a React-controlled field's value the way typing would, so its onChange runs. */
function setFieldValue(field: TextField, value: string) {
  const proto = field instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
  Object.getOwnPropertyDescriptor(proto, "value")?.set?.call(field, value);
  field.dispatchEvent(new Event("input", { bubbles: true }));
}

type Added = { key: number; name: string; quantity: string; unit: string };

/** The selling screen for the caller's open register session. */
export function Till({ session }: { session: RegisterSession }) {
  const { data: me } = useMe();
  const client = useQueryClient();
  const products = useRef(new Map<string, ProductDetail>());
  const scanRef = useRef<HTMLInputElement>(null);
  const [code, setCode] = useState("");
  const [lines, setLines] = useState<CartLine[]>([]);
  const linesRef = useRef(lines);
  const [added, setAdded] = useState<Added | null>(null);
  const [customer, setCustomer] = useState<CustomerChoice>({ customer: null, name: "", phone: "" });
  const [resumed, setResumed] = useState<string | null>(null);
  const [panel, setPanel] = useState<Panel>(null);
  const [done, setDone] = useState<Sale | null>(null);
  const [matches, setMatches] = useState<Variant[] | null>(null);
  // "Tap again to clear" is armed for this exact cart: any change to it disarms it.
  const [clearArmed, setClearArmed] = useState<CartLine[] | null>(null);
  const confirmClear = clearArmed !== null && clearArmed === lines;
  const branch = session.branch;

  useEffect(() => {
    if (!clearArmed) return;
    const timer = window.setTimeout(() => setClearArmed(null), 4000);
    return () => window.clearTimeout(timer);
  }, [clearArmed]);

  useEffect(() => {
    linesRef.current = lines;
  }, [lines]);

  async function addVariant(variant: Variant, scannedUnit?: string | null) {
    const product = await unitsFor(variant.product, products.current);
    const units = sellUnits(product);
    const unit = units.find((u) => u.code === scannedUnit) ?? units[0];
    const line = newLine({ variant: variant.id, sku: variant.sku, name: variant.display_name, tracking: product.tracking ?? "none", units, unit: unit.id });
    const current = linesRef.current;
    const target = findRepeat(current, line)?.key ?? line.key;
    const next = addScanned(current, line);
    const hit = next.find((l) => l.key === target);
    linesRef.current = next;
    setLines(next);
    setAdded(hit ? { key: hit.key, name: hit.name, quantity: hit.quantity, unit: unit.code } : null);
    setDone(null);
  }

  // Confirm each scan where the cashier is looking: bring the line into view and
  // flash it. The status line under the scan field says the same for screen readers.
  useEffect(() => {
    if (!added) return;
    const row = document.getElementById(`cart-line-${added.key}`);
    if (!row) return;
    row.scrollIntoView({ block: "nearest" });
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    row.animate([{ backgroundColor: "color-mix(in srgb, var(--brand-gold) 30%, transparent)" }, { backgroundColor: "transparent" }], {
      duration: 900,
      easing: "cubic-bezier(0.16, 1, 0.3, 1)",
    });
  }, [added]);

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
    onSuccess: (wasAdded) => {
      if (wasAdded) setCode("");
      scanRef.current?.focus();
    },
  });

  // A USB scanner types into whatever has focus. Keep its codes out of the
  // quantity, discount and customer fields: a fast burst ending in Enter there is a
  // scan, so the field gets its old value back and the code goes to the cart. With
  // nothing text-like focused (a button, a unit select, the page), typing goes
  // straight to the scan field. Serial-number fields take scans on purpose.
  const detector = useRef<ScanDetector | null>(null);
  const held = useRef<{ field: TextField; before: string } | null>(null);
  const flushTimer = useRef<number | undefined>(undefined);
  const onKeyDown = useEffectEvent((e: KeyboardEvent) => {
    const scanField = scanRef.current;
    if (panel !== null || !scanField || e.target === scanField || e.ctrlKey || e.metaKey || e.altKey || e.isComposing) return;
    if (e.target instanceof Element && e.target.closest("[data-scan-input]")) return;
    const field = textField(e.target);
    if (!field) {
      if (e.key.length === 1 && e.key !== " ") scanField.focus();
      return;
    }
    detector.current ??= new ScanDetector();
    const step = detector.current.key(e.key, e.timeStamp);
    window.clearTimeout(flushTimer.current);
    if (step.kind === "pass") {
      if (step.release && held.current?.field.isConnected) setFieldValue(held.current.field, held.current.field.value + step.release);
      if (e.key.length === 1) held.current = { field, before: field.value };
      return;
    }
    e.preventDefault();
    if (step.kind === "hold") {
      // A burst that stops without Enter was a person typing fast: give the keys back.
      flushTimer.current = window.setTimeout(() => {
        const keys = detector.current?.flush();
        if (keys && held.current?.field.isConnected) setFieldValue(held.current.field, held.current.field.value + keys);
      }, SCAN_GAP_MS * 3);
      return;
    }
    if (held.current?.field.isConnected) setFieldValue(held.current.field, held.current.before);
    held.current = null;
    scanField.focus();
    setCode("");
    scan.mutate(step.code);
  });
  useEffect(() => {
    const listener = (e: KeyboardEvent) => onKeyDown(e);
    window.addEventListener("keydown", listener, true);
    return () => {
      window.removeEventListener("keydown", listener, true);
      window.clearTimeout(flushTimer.current);
    };
  }, []);

  // Whenever a dialog closes, the till is ready for the next scan.
  useEffect(() => {
    if (panel === null) scanRef.current?.focus();
  }, [panel]);

  const problems = lines.map(lineProblem);
  const warnings = lines.map(lineWarning);
  const broken = problems.filter((p) => p !== null).length;
  const valid = lines.length > 0 && broken === 0;
  const body = { session: session.id, customer: customer.customer?.id ?? null, lines: lines.map(lineBody) };
  // Price every line that is filled in correctly, so one half-typed quantity does
  // not blank the rest of the cart. The total and Pay wait until every line is right.
  const quotable = lines.filter((_, i) => problems[i] === null);
  const quoteBody = { ...body, lines: quotable.map(lineBody) };
  const quote = useQuery({
    queryKey: ["pos-quote", quoteBody],
    queryFn: () => api<Quote>("/sales/quote/", { method: "POST", body: quoteBody }),
    enabled: quotable.length > 0,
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
    setAdded(null);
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
  const priced = new Map<number, QuoteLine>();
  if (q && q.lines.length === quotable.length && q.lines.every((ql, i) => ql.variant === quotable[i].variant)) {
    quotable.forEach((l, i) => priced.set(l.key, q.lines[i]));
  }
  // Totals only for a cart whose every line is priced.
  const totals = valid && q && priced.size === lines.length ? q : null;

  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-4 lg:grid-cols-[minmax(0,1fr)_320px] xl:grid-cols-[minmax(0,1fr)_360px]">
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
          <p role="status" aria-live="polite" className="min-h-5 text-sm" data-testid="scan-status">
            {added && !scan.error ? (
              <>
                Added <span className="font-medium">{added.name}</span> · quantity {added.quantity} {added.unit}
              </>
            ) : null}
          </p>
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
            <div className="space-y-4 text-center" role="status">
              {done.change_given !== "0.00" ? (
                // The change is what the cashier has to act on now: it is the headline.
                <div>
                  <p className="text-sm font-medium text-muted">Give change</p>
                  <p className="text-5xl font-bold tabular-nums text-navy">
                    <span data-testid="change-due">{done.change_given}</span> <span className="text-xl font-semibold text-muted">{done.currency}</span>
                  </p>
                </div>
              ) : (
                <p className="text-xl font-semibold text-success">Paid in full</p>
              )}
              <p className="text-sm text-muted">
                Sale <span className="font-mono font-medium text-foreground" data-testid="sale-number">{done.number}</span> · Total{" "}
                <span className="tabular-nums">{groupDigits(done.total)}</span> {done.currency}
              </p>
              <div className="flex justify-center gap-2">
                <Link href={`/pos/receipts/${done.id}`} className="inline-flex h-12 items-center rounded-md bg-blue px-6 text-base font-medium text-white hover:bg-navy">
                  Print receipt
                </Link>
                <Button variant="secondary" className="h-12 px-6 text-base" onClick={() => setDone(null)}>
                  New sale
                </Button>
              </div>
            </div>
          </Card>
        ) : null}

        <Card title={resumed ? "Cart (resumed sale)" : "Cart"}>
          {lines.length === 0 ? (
            <div className="py-10 text-center">
              <p className="text-lg font-semibold text-navy">Scan an item to start a sale</p>
              <p className="mt-1 text-sm text-muted">Or type a SKU or product name in the field above.</p>
            </div>
          ) : (
            <ul className="divide-y divide-border" aria-label="Cart">
              {lines.map((l, i) => {
                const price = priced.get(l.key);
                const note = problems[i] ?? warnings[i];
                // Two rows: what it is and what it costs (read at a glance), then the
                // controls at counter size. The line total sits where the eye lands.
                return (
                  <li key={l.key} id={`cart-line-${l.key}`} className="space-y-3 rounded-md py-4 first:pt-1" aria-label={l.sku}>
                    <div className="flex items-start justify-between gap-4">
                      <div className="min-w-0">
                        <p className="text-base font-semibold leading-snug">{l.name}</p>
                        <p className="mt-0.5 text-sm text-muted">
                          <span className="font-mono text-xs">{l.sku}</span>
                          {price ? (
                            <>
                              {" · "}
                              <span className="tabular-nums text-foreground">{formatPrice(price.unit_price)}</span> / {price.unit_code}
                              {price.discount_amount !== "0.00" ? <> (was {formatPrice(price.resolved_unit_price)})</> : null}
                            </>
                          ) : null}
                        </p>
                        {price?.needs_approval ? (
                          <p className="mt-1">
                            <Badge tone="warning">Manager approval at payment</Badge>
                          </p>
                        ) : null}
                      </div>
                      <p className={`shrink-0 text-right text-xl font-bold tabular-nums ${problems[i] ? "text-muted" : "text-navy"}`} data-testid={`line-total-${l.sku}`}>
                        {price ? groupDigits(price.line_total) : problems[i] ? "—" : "…"}
                      </p>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      <div className="flex items-center">
                        <Button type="button" variant="secondary" className="h-12 w-12 rounded-e-none px-0" aria-label={`One less ${l.sku}`} onClick={() => update(l.key, { quantity: stepQuantity(l.quantity, -1) })}>
                          <MinusIcon />
                        </Button>
                        <label className="sr-only" htmlFor={`qty-${l.key}`}>
                          Quantity of {l.sku}
                        </label>
                        <Input
                          id={`qty-${l.key}`}
                          inputMode="decimal"
                          autoComplete="off"
                          className="-mx-px h-12 w-20 rounded-none text-center text-base font-semibold tabular-nums"
                          value={l.quantity}
                          aria-invalid={problems[i] ? true : undefined}
                          aria-describedby={note ? `note-${l.key}` : undefined}
                          onChange={(e) => update(l.key, { quantity: e.target.value })}
                          onFocus={(e) => e.currentTarget.select()}
                        />
                        <Button type="button" variant="secondary" className="h-12 w-12 rounded-s-none px-0" aria-label={`One more ${l.sku}`} onClick={() => update(l.key, { quantity: stepQuantity(l.quantity, 1) })}>
                          <PlusIcon />
                        </Button>
                      </div>
                      {l.units.length > 1 ? (
                        <>
                          <label className="sr-only" htmlFor={`unit-${l.key}`}>
                            Unit of {l.sku}
                          </label>
                          <Select id={`unit-${l.key}`} className="h-12 w-24" value={l.unit} onChange={(e) => update(l.key, { unit: e.target.value })}>
                            {l.units.map((u) => (
                              <option key={u.id} value={u.id}>
                                {u.code}
                              </option>
                            ))}
                          </Select>
                        </>
                      ) : (
                        <span className="px-1 text-sm text-muted">{l.units[0]?.code}</span>
                      )}
                      <label className="ms-auto flex items-center gap-2 text-sm text-muted" htmlFor={`disc-${l.key}`}>
                        <span>
                          Discount<span className="sr-only"> % for {l.sku}</span>
                        </span>
                        <span className="relative">
                          <Input id={`disc-${l.key}`} inputMode="decimal" autoComplete="off" placeholder="0" className="h-12 w-20 pe-7 text-end tabular-nums" value={l.discount} onChange={(e) => update(l.key, { discount: e.target.value })} />
                          <span className="pointer-events-none absolute inset-y-0 end-3 flex items-center" aria-hidden="true">
                            %
                          </span>
                        </span>
                      </label>
                      <Button type="button" variant="ghost" className="h-12 w-12 px-0 text-muted hover:bg-danger/10 hover:text-danger" aria-label={`Remove ${l.sku}`} onClick={() => setLines((ls) => ls.filter((x) => x.key !== l.key))}>
                        <CloseIcon />
                      </Button>
                    </div>
                    {problems[i] ? (
                      <p id={`note-${l.key}`} className="text-sm font-medium text-danger">
                        {problems[i]}
                      </p>
                    ) : warnings[i] ? (
                      <p id={`note-${l.key}`} data-testid={`line-warning-${l.sku}`}>
                        <Badge tone="warning">{warnings[i]}</Badge>
                      </p>
                    ) : null}
                    {l.tracking === "serial" ? (
                      <Field label={`Serial numbers for ${l.sku}`} htmlFor={`serials-${l.key}`} hint="Scan each unit; separate with spaces">
                        <Input id={`serials-${l.key}`} data-scan-input className="h-12 font-mono" value={l.serials} onChange={(e) => update(l.key, { serials: e.target.value })} />
                      </Field>
                    ) : null}
                  </li>
                );
              })}
            </ul>
          )}
          {quote.error && quotable.length > 0 ? (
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
          <dl className="grid grid-cols-[1fr_auto] items-baseline gap-y-1 text-sm">
            <dt className="text-muted">Subtotal</dt>
            <dd className="text-right tabular-nums">{totals ? groupDigits(totals.subtotal) : "—"}</dd>
            {totals && totals.discount_total !== "0.00" ? (
              <>
                <dt className="text-muted">Discount</dt>
                <dd className="text-right tabular-nums text-success">−{groupDigits(totals.discount_total)}</dd>
              </>
            ) : null}
            <div className="col-span-2 mt-2 grid grid-cols-subgrid items-baseline border-t border-border pt-3">
              <dt className="text-base font-bold">
                Total <span className="text-sm font-medium text-muted">{q?.currency ?? ""}</span>
              </dt>
              <dd className="text-right text-3xl font-bold tabular-nums text-navy" data-testid="cart-total">
                {lines.length === 0 ? "0.00" : totals ? groupDigits(totals.total) : "—"}
              </dd>
            </div>
          </dl>
          <p className="min-h-5 text-right text-xs text-muted" aria-live="polite">
            {quote.isFetching && quotable.length > 0 ? "Updating prices…" : ""}
          </p>
          {broken > 0 ? (
            <p className="mt-2 text-sm text-danger" role="status" data-testid="cart-fix">
              {broken === 1 ? "Fix the line marked in red to see the total." : `Fix the ${broken} lines marked in red to see the total.`}
            </p>
          ) : warnings.some(Boolean) ? (
            <p className="mt-2 text-sm" role="status">
              Check the large quantity before taking payment.
            </p>
          ) : null}
          <div className="mt-4 grid gap-2">
            <Button className="h-14 text-lg" disabled={!totals || quote.isFetching || Boolean(quote.error)} onClick={() => setPanel("pay")}>
              Pay
            </Button>
            <div className="grid grid-cols-2 gap-2">
              <Button variant="secondary" className="h-11" disabled={!valid || suspend.isPending} onClick={() => suspend.mutate()}>
                Suspend
              </Button>
              <Button
                variant="secondary"
                className={`h-11 ${confirmClear ? "border-danger text-danger" : ""}`}
                disabled={!lines.length}
                onClick={() => {
                  // A long cart takes a second tap to throw away; a short one clears at once.
                  if (lines.length > 2 && !confirmClear) setClearArmed(lines);
                  else clear();
                }}
              >
                {confirmClear ? "Tap again to clear" : "Clear"}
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
            <Button variant="secondary" className="h-11 border-danger/40 text-danger hover:bg-danger/10" onClick={() => setPanel("close")}>
              Close register
            </Button>
          </div>
        </Card>
      </div>

      {panel === "pay" && totals ? (
        <PaymentDialog
          session={session}
          quote={totals}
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
