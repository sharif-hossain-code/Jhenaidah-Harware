"use client";

import { formatPrice, formatQuantity } from "@/lib/decimal";
import { formatDateTime } from "@/lib/permissions";
import { methodLabel, type Sale, type SaleReturn } from "@/lib/pos";
import { amountInWords, barcodeBars, code128, METHOD_LABEL_AR, netUnitPrice, totalQuantity } from "@/lib/receipt";

const RECEIPT_TIME = new Intl.DateTimeFormat("en-US", {
  timeZone: "Asia/Qatar",
  month: "short",
  day: "2-digit",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hourCycle: "h23",
});

const CURRENCY_NAMES: Record<string, string> = { QAR: "Qatari Riyal" };

const DEFAULT_FOOTER =
  "Goods can be returned with this receipt. Thank you for your business.";
const DEFAULT_FOOTER_AR =
  "يمكن إرجاع البضاعة مع هذا الإيصال. شكراً لتعاملكم معنا.";

/**
 * An 80 mm sales invoice in the shop's layout: bilingual header, one block per item
 * (code and name, then unit, original price, quantity, net price and total), totals
 * with the amount in words, the item count and a barcode of the invoice number.
 *
 * The browser prints it (Ctrl+P or the Print button); thermal printers that install
 * as a system printer work this way. Direct ESC/POS and cash drawer control need a
 * local print bridge, which is not part of this phase.
 */
export function SaleReceipt({ sale }: { sale: Sale }) {
  const when = sale.completed_at ?? sale.created_at;
  const methods = [...new Set(sale.payments.map((p) => p.method))];
  const title =
    sale.status === "completed" ? null : sale.status_label.toUpperCase();
  const words = amountInWords(sale.total, sale.currency);
  const currencyName = CURRENCY_NAMES[sale.currency];
  return (
    <article
      className="receipt mx-auto w-[80mm] max-w-full bg-white p-3 font-sans text-[11px] leading-snug text-black"
      aria-label="Receipt"
    >
      <header className="text-center">
        {sale.organization_name_ar ? (
          <p dir="rtl" lang="ar" className="text-lg font-bold">
            {sale.organization_name_ar}
          </p>
        ) : null}
        <p className="text-[15px] font-bold">{sale.organization_name}</p>
        {sale.branch_address_ar ? (
          <p dir="rtl" lang="ar">
            {sale.branch_address_ar}
          </p>
        ) : null}
        {sale.branch_email || sale.branch_address ? (
          <p>
            {sale.branch_email ? `E:${sale.branch_email} ` : ""}
            {sale.branch_address}
          </p>
        ) : null}
        {sale.branch_phone ? <p>T:{sale.branch_phone}</p> : null}
        <p className="mt-2 text-[13px]">
          POS Sales Invoice{" "}
          <span dir="rtl" lang="ar">
            فاتورة بيع
          </span>
        </p>
        {title ? <p className="font-bold">{title}</p> : null}
        {methods.length ? (
          <p className="text-[13px]" data-testid="receipt-methods">
            {methods.map((m, i) => (
              <span key={m}>
                {i > 0 ? " + " : ""}
                {methodLabel(m).toUpperCase()} |{" "}
                <span dir="rtl" lang="ar">
                  {METHOD_LABEL_AR[m] ?? ""}
                </span>
              </span>
            ))}
          </p>
        ) : null}
      </header>

      <div className="mt-2 grid grid-cols-[1fr_auto] gap-x-2">
        <p>
          Invoice <Ar>فاتورة</Ar>{" "}
          <span className="whitespace-nowrap" data-testid="receipt-number">{sale.number || "—"}</span>
        </p>
        <p className="text-right uppercase">
          {RECEIPT_TIME.format(new Date(when)).replace(/,(?= \d{2}:)/, "")}
        </p>
      </div>
      <p>
        Customer <Ar>الزبون</Ar>{" "}
        {sale.customer_name
          ? `${sale.customer_name}${sale.customer_code ? ` (${sale.customer_code})` : ""}`
          : ""}
      </p>
      <p>
        Cashier <Ar>البائع</Ar> {sale.completed_by ?? sale.created_by ?? ""}
        {sale.register_code ? ` · ${sale.register_code}` : ""}
      </p>
      <p>Remark {sale.note}</p>

      <div className="mt-1 border-y border-black py-0.5 text-[10px] leading-tight">
        <div className={ROW}>
          <span>Code / Item Name</span>
          <span>UOM</span>
          <span className="text-right">ORG</span>
          <span className="text-right">QTY</span>
          <span className="whitespace-nowrap text-right">Disc. Price</span>
          <span className="text-right">Total</span>
        </div>
        <div className={ROW} dir="ltr" lang="ar">
          <span>كود / اسم الصنف</span>
          <span>وحدة</span>
          <span className="text-right">سعر</span>
          <span className="text-right">كمية</span>
          <span className="whitespace-nowrap text-right">سعر الخصم</span>
          <span className="text-right">الاجمالي</span>
        </div>
      </div>

      <ul className="divide-y divide-dashed divide-black/40">
        {sale.lines.map((l) => {
          const net = netUnitPrice(l.line_total, l.quantity);
          const original = formatPrice(l.resolved_unit_price);
          return (
            <li key={l.id} className="py-1">
              <p className="uppercase">
                {l.barcode} | {l.item_name} |
              </p>
              {l.item_name_ar ? (
                <p dir="rtl" lang="ar">
                  {l.item_name_ar}
                </p>
              ) : null}
              <div className={ROW}>
                <span />
                <span>{l.unit_code}</span>
                <span className="text-right">
                  {original !== formatPrice(net) ? original : ""}
                </span>
                <span className="text-right">{formatQuantity(l.quantity)}</span>
                <span className="text-right">{formatPrice(net)}</span>
                <span className="text-right">{l.line_total}</span>
              </div>
              {l.serials.length ? <p>S/N {l.serials.join(", ")}</p> : null}
            </li>
          );
        })}
      </ul>

      <div className="mt-1 grid grid-cols-[1fr_auto_auto] items-start gap-x-2 border-t border-black pt-1">
        <p className="row-span-4 self-center" data-testid="receipt-words">
          {currencyName ? `${currencyName}: ` : ""}
          {words}
        </p>
        <TotalRow en="Total" ar="الاجمالي" value={sale.subtotal} />
        <TotalRow en="Discount" ar="حسم" value={sale.discount_total} />
        <TotalRow
          en="Net"
          ar="الصافي"
          value={sale.total}
          testId="receipt-total"
        />
        <TotalRow en="Paid" ar="المدفوع" value={sale.paid_total} />
      </div>
      {sale.change_given !== "0.00" ? (
        <p className="text-right">
          Change <Ar>الباقي</Ar> {sale.change_given}
        </p>
      ) : null}
      {sale.payments.length > 1 || sale.payments.some((p) => p.reference) ? (
        <ul className="mt-1 text-right">
          {sale.payments.map((p) => (
            <li key={p.id}>
              {methodLabel(p.method)}
              {p.reference ? ` ${p.reference}` : ""}: {p.amount}
            </li>
          ))}
        </ul>
      ) : null}
      {sale.due_date ? (
        <p className="mt-2 text-center">
          Charged to {sale.customer_name}&apos;s account, due {sale.due_date}.
        </p>
      ) : null}

      <footer className="mt-3 text-center">
        <p className="text-[12px]">*** Customer Copy ***</p>
        <p className="text-[15px] font-bold" data-testid="receipt-item-count">
          TOTAL ITEMS QTY {totalQuantity(sale.lines.map((l) => l.quantity))}
        </p>
        {sale.number ? <Barcode value={sale.number} /> : null}
        <p className="mt-2 text-[12px]">
          {sale.receipt_footer || DEFAULT_FOOTER}
        </p>
        <p dir="rtl" lang="ar" className="text-[12px]">
          {sale.receipt_footer_ar || DEFAULT_FOOTER_AR}
        </p>
      </footer>
    </article>
  );
}

const ROW = "grid grid-cols-[7fr_3fr_3fr_2fr_4fr_4fr] gap-x-1";

function Ar({ children }: { children: string }) {
  return (
    <span dir="rtl" lang="ar">
      {children}
    </span>
  );
}

function TotalRow({
  en,
  ar,
  value,
  testId,
}: {
  en: string;
  ar: string;
  value: string;
  testId?: string;
}) {
  return (
    <>
      <span className="col-start-2 text-right">
        {en} <Ar>{ar}</Ar>
      </span>
      <span className="text-right font-bold tabular-nums" data-testid={testId}>
        {value}
      </span>
    </>
  );
}

/** The invoice number as a Code 128 barcode, so the receipt can be scanned for returns. */
function Barcode({ value }: { value: string }) {
  const widths = code128(value);
  if (!widths) return null;
  const { bars, width } = barcodeBars(widths, 10);
  return (
    <svg
      role="img"
      aria-label={`Barcode ${value}`}
      viewBox={`0 0 ${width} 40`}
      preserveAspectRatio="none"
      className="mx-auto mt-1 h-10 w-[60mm] max-w-full"
      shapeRendering="crispEdges"
    >
      {bars.map((b) => (
        <rect key={b.x} x={b.x} y={0} width={b.width} height={40} />
      ))}
    </svg>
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
