/**
 * Display helpers for decimal strings from the API. Prices and quantities stay
 * strings end to end: the browser never does arithmetic on money (the backend
 * computes every total).
 */

const DECIMAL = /^-?\d+(\.\d+)?$/;

/** "35.0000" → "35.00", "0.1500" → "0.15", "33.3333" → "33.3333". */
export function formatPrice(value: string | null | undefined): string {
  if (value === null || value === undefined || value === "") return "—";
  if (!DECIMAL.test(value)) return value;
  const [whole, fraction = ""] = value.split(".");
  const trimmed = fraction.replace(/0+$/, "");
  return `${whole}.${trimmed.padEnd(2, "0")}`;
}

/**
 * Thousands separators for an amount the API already formatted: "20205.20" →
 * "20,205.20". Display only; anything that is not a plain decimal is left alone.
 */
export function groupDigits(value: string | null | undefined): string {
  if (value === null || value === undefined || value === "") return "—";
  if (!DECIMAL.test(value)) return value;
  const negative = value.startsWith("-");
  const [whole, fraction] = (negative ? value.slice(1) : value).split(".");
  const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return `${negative ? "-" : ""}${grouped}${fraction !== undefined ? `.${fraction}` : ""}`;
}

/** "14.4000" → "14.4", "3.0000" → "3", "1.440000" → "1.44". */
export function formatQuantity(value: string | null | undefined): string {
  if (value === null || value === undefined || value === "") return "—";
  if (!DECIMAL.test(value)) return value;
  const [whole, fraction = ""] = value.split(".");
  const trimmed = fraction.replace(/0+$/, "");
  return trimmed ? `${whole}.${trimmed}` : whole;
}

/** True if the text is a non-negative decimal with at most `places` decimal places. */
export function isDecimal(text: string, places = 4): boolean {
  const match = /^\d+(?:\.(\d+))?$/.exec(text.trim());
  return Boolean(match) && (match?.[1]?.length ?? 0) <= places;
}
