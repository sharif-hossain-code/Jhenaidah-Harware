"use client";

import { formatPrice, formatQuantity } from "@/lib/decimal";
import { formatDateTime } from "@/lib/permissions";
import { methodLabel, type Sale, type SaleReturn } from "@/lib/pos";

/**
 * An 80 mm receipt. The browser prints it (Ctrl+P or the Print button); thermal
 * printers that install as a system printer work this way. Direct ESC/POS and cash
 * drawer control need a local print bridge, which is not part of this phase.
 */
export function SaleReceipt({ sale }: { sale: Sale }) {
  return (
    <article className="receipt mx-auto w-[80mm] max-w-full bg-white p-3 font-mono text-[12px] leading-snug text-black" aria-label="Receipt">
      <header className="text-center">
        <p className="text-sm font-bold">{sale.organization_name}</p>
        <p>{sale.branch_name}</p>
        {sale.branch_address ? <p>{sale.branch_address}</p> : null}
        {sale.branch_phone ? <p>Tel {sale.branch_phone}</p> : null}
        <p className="mt-2 font-bold">{sale.status === "completed" ? "INVOICE / RECEIPT" : sale.status_label.toUpperCase()}</p>
      </header>
      <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-2">
        <dt>No.</dt>
        <dd data-testid="receipt-number">{sale.number || "—"}</dd>
        <dt>Date</dt>
        <dd>{formatDateTime(sale.completed_at ?? sale.created_at)}</dd>
        <dt>Till</dt>
        <dd>
          {sale.register_code ?? "—"} · {sale.completed_by ?? sale.created_by}
        </dd>
        {sale.customer_name ? (
          <>
            <dt>Customer</dt>
            <dd>
              {sale.customer_name}
              {sale.customer_code ? ` (${sale.customer_code})` : ""}
            </dd>
          </>
        ) : null}
      </dl>
      <hr className="my-2 border-dashed border-black" />
      <ul className="space-y-1">
        {sale.lines.map((l) => (
          <li key={l.id}>
            <p>{l.item_name}</p>
            {l.item_name_ar ? (
              <p dir="rtl" lang="ar">
                {l.item_name_ar}
              </p>
            ) : null}
            <p className="flex justify-between gap-2">
              <span>
                {formatQuantity(l.quantity)} {l.unit_code} × {formatPrice(l.unit_price)}
              </span>
              <span>{l.line_total}</span>
            </p>
            {l.discount_amount !== "0.00" ? <p className="text-right">discount −{l.discount_amount}</p> : null}
            {l.serials.length ? <p>S/N {l.serials.join(", ")}</p> : null}
          </li>
        ))}
      </ul>
      <hr className="my-2 border-dashed border-black" />
      <dl className="grid grid-cols-[1fr_auto] gap-x-2">
        {sale.discount_total !== "0.00" ? (
          <>
            <dt>Subtotal</dt>
            <dd className="text-right">{sale.subtotal}</dd>
            <dt>Discount</dt>
            <dd className="text-right">−{sale.discount_total}</dd>
          </>
        ) : null}
        <dt className="font-bold">TOTAL {sale.currency}</dt>
        <dd className="text-right font-bold" data-testid="receipt-total">
          {sale.total}
        </dd>
        {sale.payments.map((p) => (
          <PaymentRow key={p.id} label={`${methodLabel(p.method)}${p.reference ? ` ${p.reference}` : ""}`} amount={p.method === "cash" ? p.tendered : p.amount} />
        ))}
        {sale.change_given !== "0.00" ? <PaymentRow label="Change" amount={sale.change_given} /> : null}
      </dl>
      {sale.due_date ? <p className="mt-2 text-center">Charged to {sale.customer_name}&apos;s account, due {sale.due_date}.</p> : null}
      <footer className="mt-3 text-center">
        <p>Goods can be returned with this receipt.</p>
        <p>Thank you for your business.</p>
      </footer>
    </article>
  );
}

function PaymentRow({ label, amount }: { label: string; amount: string }) {
  return (
    <>
      <dt>{label}</dt>
      <dd className="text-right">{amount}</dd>
    </>
  );
}

export function ReturnReceipt({ ret }: { ret: SaleReturn }) {
  return (
    <article className="receipt mx-auto w-[80mm] max-w-full bg-white p-3 font-mono text-[12px] leading-snug text-black" aria-label="Refund receipt">
      <header className="text-center">
        <p className="text-sm font-bold">{ret.branch_name}</p>
        <p className="mt-2 font-bold">REFUND</p>
      </header>
      <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-2">
        <dt>No.</dt>
        <dd data-testid="refund-number">{ret.number}</dd>
        <dt>Sale</dt>
        <dd>{ret.sale_number}</dd>
        <dt>Date</dt>
        <dd>{formatDateTime(ret.created_at)}</dd>
        <dt>Reason</dt>
        <dd>{ret.reason}</dd>
        <dt>Approved</dt>
        <dd>{ret.approved_by}</dd>
      </dl>
      <hr className="my-2 border-dashed border-black" />
      <ul className="space-y-1">
        {ret.lines.map((l) => (
          <li key={l.id} className="flex justify-between gap-2">
            <span>
              {l.item_name} {formatQuantity(l.quantity)} {l.unit_code}
            </span>
            <span>{l.amount}</span>
          </li>
        ))}
      </ul>
      <hr className="my-2 border-dashed border-black" />
      <p className="flex justify-between font-bold">
        <span>
          REFUND ({methodLabel(ret.refund_method)}
          {ret.refund_reference ? ` ${ret.refund_reference}` : ""})
        </span>
        <span data-testid="refund-total">{ret.refund_total}</span>
      </p>
    </article>
  );
}
