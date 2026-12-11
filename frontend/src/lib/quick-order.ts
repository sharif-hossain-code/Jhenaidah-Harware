/**
 * Quick order by SKU: turn what the buyer typed or pasted into lines for the server to
 * check. The browser only splits the text; the server matches codes, checks units and
 * quantities, and prices every line (`POST /shop/quick-order/check/`).
 */
import type { Cart, CartInputLine } from "./shop";

export const QUICK_ORDER_MAX_LINES = 100;

export type QuickInput = { code: string; quantity: string; unit?: string };

export type QuickError =
  | ""
  | "unknown_code"
  | "not_sold_online"
  | "invalid_unit"
  | "invalid_quantity"
  | "no_price"
  | "unavailable";

export type QuickItem = Partial<Cart["lines"][number]> & Pick<Cart["lines"][number], "variant" | "sku" | "slug" | "name" | "name_ar" | "units" | "unit_info">;

export type QuickCheckResult = {
  lines: {
    row: number;
    code: string;
    quantity_text: string;
    unit_code: string;
    error: QuickError;
    item: QuickItem | null;
  }[];
  ok_count: number;
  currency: string;
  signed_in: boolean;
};

// Arabic-Indic and Eastern Arabic-Indic digits, and the Arabic decimal separator.
const ARABIC_DIGITS: Record<string, string> = {
  "٠": "0", "١": "1", "٢": "2", "٣": "3", "٤": "4", "٥": "5", "٦": "6", "٧": "7", "٨": "8", "٩": "9",
  "۰": "0", "۱": "1", "۲": "2", "۳": "3", "۴": "4", "۵": "5", "۶": "6", "۷": "7", "۸": "8", "۹": "9",
  "٫": ".",
};

export function westernDigits(text: string): string {
  return text.replace(/[٠-٩۰-۹٫]/g, (c) => ARABIC_DIGITS[c] ?? c);
}

/**
 * One item per line: code, then quantity (1 when left out), then an optional unit code.
 * Spaces, tabs (pasted from a spreadsheet), commas and semicolons all separate. Blank
 * lines are skipped. Decimals use a dot.
 */
export function parseQuickOrder(text: string): QuickInput[] {
  const lines: QuickInput[] = [];
  for (const raw of text.split(/\r?\n/)) {
    const parts = westernDigits(raw)
      .trim()
      .split(/[\t;,]+|\s+/)
      .map((p) => p.trim())
      .filter(Boolean);
    if (parts.length === 0) continue;
    const [code, quantity = "1", unit] = parts;
    lines.push(unit ? { code, quantity, unit } : { code, quantity });
  }
  return lines;
}

/** The lines the server could not take, written back as text so the buyer can fix them. */
export function linesToText(lines: QuickInput[]): string {
  return lines.map((l) => [l.code, l.quantity, l.unit].filter(Boolean).join(" ")).join("\n");
}

/** The cart with these lines added; the server adds repeats of the same item together. */
export function cartWithAll(cart: Cart | undefined, adds: CartInputLine[]): CartInputLine[] {
  const lines: CartInputLine[] = (cart?.lines ?? []).map((l) => ({ variant: l.variant, unit: l.unit, quantity: l.quantity }));
  return [...lines, ...adds];
}
