/**
 * The till's cart. It holds what the cashier scanned and typed; it never decides a
 * price. The backend prices the cart (quote) and again at checkout.
 */

export type CartUnit = { id: string; code: string; factor: string };

export type CartLine = {
  key: number;
  variant: string;
  sku: string;
  name: string;
  tracking: string;
  units: CartUnit[];
  unit: string;
  quantity: string;
  /** Discount percentage as typed ("" = none). */
  discount: string;
  /** Serial numbers as typed, separated by spaces or commas. */
  serials: string;
};

let nextKey = 1;

export function newLine(fields: Omit<CartLine, "key" | "quantity" | "discount" | "serials"> & Partial<CartLine>): CartLine {
  return { quantity: "1", discount: "", serials: "", ...fields, key: nextKey++ };
}

/** The existing line a scan of `line` adds to, if any. */
export function findRepeat(lines: CartLine[], line: CartLine): CartLine | undefined {
  return lines.find(
    (l) => l.variant === line.variant && l.unit === line.unit && l.tracking !== "serial" && /^\d+$/.test(l.quantity),
  );
}

/** Add a scanned item: a repeat scan of the same item and unit adds one more. */
export function addScanned(lines: CartLine[], line: CartLine): CartLine[] {
  const same = findRepeat(lines, line);
  if (!same) return [...lines, line];
  return lines.map((l) => (l === same ? { ...l, quantity: String(Number(l.quantity) + 1) } : l));
}

/** Step a whole-number quantity up or down; other quantities are typed. */
export function stepQuantity(quantity: string, delta: 1 | -1): string {
  if (!/^\d+$/.test(quantity)) return quantity;
  return String(Math.max(1, Number(quantity) + delta));
}

const QTY = /^\d+(?:\.\d{1,4})?$/;
const PERCENT = /^\d{1,3}(?:\.\d{1,2})?$/;

export function lineProblem(line: CartLine): string | null {
  if (!QTY.test(line.quantity.trim()) || /^0+(\.0+)?$/.test(line.quantity.trim())) return "Enter a quantity above zero.";
  if (line.discount.trim() && (!PERCENT.test(line.discount.trim()) || Number(line.discount) > 100)) return "Discount must be 0 to 100%.";
  return null;
}

/**
 * Quantities from this size up get a "check it" warning on the till. It never blocks
 * the sale (contractors do buy a thousand screws); it catches a barcode or a stray
 * keystroke that ended up in the quantity.
 */
export const LARGE_QUANTITY = 1000;

export function lineWarning(line: CartLine): string | null {
  if (lineProblem(line) !== null) return null;
  return Number(line.quantity) >= LARGE_QUANTITY ? "Large quantity. Check it before taking payment." : null;
}

export function splitSerialText(text: string): string[] {
  return text
    .split(/[\s,]+/)
    .map((s) => s.trim())
    .filter(Boolean);
}

/** The API body for one cart line. */
export function lineBody(line: CartLine) {
  const discount = line.discount.trim();
  return {
    variant: line.variant,
    unit: line.unit,
    quantity: line.quantity.trim(),
    ...(discount && Number(discount) > 0 ? { discount_percent: discount } : {}),
    ...(line.tracking === "serial" ? { serials: splitSerialText(line.serials) } : {}),
  };
}
