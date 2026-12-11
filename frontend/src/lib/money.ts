/**
 * Exact money arithmetic for the till's display only (amount still to pay, change
 * due). Amounts are decimal strings turned into whole dirhams (cents) as BigInt, so
 * there is never a floating-point error. The backend checks every amount again.
 */

const MONEY = /^\d+(?:\.(\d{1,2}))?$/;
// BigInt() calls instead of literals: the TypeScript target is ES2017.
const ZERO = BigInt(0);
const HUNDRED = BigInt(100);

/** True for a non-negative amount with at most 2 decimal places. */
export function isMoney(text: string): boolean {
  return MONEY.test(text.trim());
}

/** "12.5" → 1250. Throws on anything that is not a non-negative 2-place amount. */
export function toCents(text: string): bigint {
  const value = text.trim();
  const match = MONEY.exec(value);
  if (!match) throw new Error(`Not an amount: ${text}`);
  const [whole, fraction = ""] = value.split(".");
  return BigInt(whole) * HUNDRED + BigInt(fraction.padEnd(2, "0"));
}

/** 1250 → "12.50"; negative values keep their sign. */
export function fromCents(cents: bigint): string {
  const negative = cents < ZERO;
  const abs = negative ? -cents : cents;
  const whole = abs / HUNDRED;
  const fraction = (abs % HUNDRED).toString().padStart(2, "0");
  return `${negative ? "-" : ""}${whole}.${fraction}`;
}

/** Qatari riyal notes a customer is likely to hand over. */
const NOTES = [5, 10, 50, 100, 200, 500].map((n) => BigInt(n) * HUNDRED);

/**
 * Cash amounts to offer as one-tap buttons for `due` cents: the exact amount, then
 * the next round sums a customer is likely to hand over (up to three), e.g. 37.50 →
 * 37.50, 40.00, 50.00, 100.00.
 */
export function cashSuggestions(due: bigint): string[] {
  if (due <= ZERO) return [];
  const rounded = new Set<bigint>();
  for (const step of [BigInt(1000), BigInt(5000), BigInt(10000), BigInt(50000)]) {
    const up = ((due + step - BigInt(1)) / step) * step;
    if (up > due) rounded.add(up);
  }
  for (const note of NOTES) if (note > due) rounded.add(note);
  const above = [...rounded].sort((a, b) => (a < b ? -1 : a > b ? 1 : 0)).slice(0, 3);
  return [due, ...above].map(fromCents);
}

/** Sum of amounts given as strings ("" counts as zero). */
export function sumMoney(values: string[]): bigint {
  return values.reduce((total, v) => total + (v.trim() ? toCents(v) : ZERO), ZERO);
}
