/**
 * Helpers for the till receipt: amounts in words, item totals and a Code 128
 * barcode of the invoice number. Pure functions, so they are unit tested.
 */

import { fromCents, toCents } from "./money";

// BigInt() calls instead of literals: the TypeScript target is ES2017.
const ZERO = BigInt(0);
const HUNDRED = BigInt(100);
const SCALE = BigInt(10000);
const TWO = BigInt(2);

const ONES = [
  "Zero",
  "One",
  "Two",
  "Three",
  "Four",
  "Five",
  "Six",
  "Seven",
  "Eight",
  "Nine",
  "Ten",
  "Eleven",
  "Twelve",
  "Thirteen",
  "Fourteen",
  "Fifteen",
  "Sixteen",
  "Seventeen",
  "Eighteen",
  "Nineteen",
];
const TENS = [
  "",
  "",
  "Twenty",
  "Thirty",
  "Forty",
  "Fifty",
  "Sixty",
  "Seventy",
  "Eighty",
  "Ninety",
];
const SCALES: [bigint, string][] = [
  [BigInt(1000000000), "Billion"],
  [BigInt(1000000), "Million"],
  [BigInt(1000), "Thousand"],
];

function underThousand(n: number): string {
  const words: string[] = [];
  if (n >= 100) {
    words.push(ONES[Math.floor(n / 100)], "Hundred");
    n %= 100;
  }
  if (n >= 20) {
    words.push(
      n % 10
        ? `${TENS[Math.floor(n / 10)]} ${ONES[n % 10]}`
        : TENS[Math.floor(n / 10)],
    );
  } else if (n > 0) {
    words.push(ONES[n]);
  }
  return words.join(" ");
}

/** Whole number in English words: 1235 → "One Thousand Two Hundred Thirty Five". */
export function numberInWords(value: bigint): string {
  if (value === ZERO) return ONES[0];
  const words: string[] = [];
  let rest = value;
  for (const [size, name] of SCALES) {
    if (rest >= size) {
      words.push(numberInWords(rest / size), name);
      rest %= size;
    }
  }
  if (rest > ZERO) words.push(underThousand(Number(rest)));
  return words.join(" ");
}

/** "35.50" → "Thirty Five QAR and 50/100", as printed under the totals. */
export function amountInWords(amount: string, currency: string): string {
  const cents = toCents(amount);
  const whole = cents / HUNDRED;
  const fraction = (cents % HUNDRED).toString().padStart(2, "0");
  return `${numberInWords(whole)} ${currency} and ${fraction}/100`;
}

/** Sum of decimal quantities with up to four places, e.g. ["1", "2.5"] → "3.5". */
export function totalQuantity(values: string[]): string {
  const scaled = values.reduce((sum, v) => {
    const [whole, frac = ""] = v.split(".");
    return (
      sum + BigInt(whole || "0") * SCALE + BigInt((frac + "0000").slice(0, 4))
    );
  }, ZERO);
  const whole = scaled / SCALE;
  const frac = (scaled % SCALE).toString().padStart(4, "0").replace(/0+$/, "");
  return frac ? `${whole}.${frac}` : whole.toString();
}

/** Net price of one unit after the line discount (line total / quantity), to 2 places. */
export function netUnitPrice(lineTotal: string, quantity: string): string {
  const [whole, frac = ""] = quantity.split(".");
  const qty =
    BigInt(whole || "0") * SCALE + BigInt((frac + "0000").slice(0, 4));
  if (qty === ZERO) return lineTotal;
  const cents = toCents(lineTotal) * SCALE;
  return fromCents((cents + qty / TWO) / qty);
}

// Code 128 bar and space widths for symbol values 0 to 106 (106 is the stop symbol).
const CODE128 = (
  "212222 222122 222221 121223 121322 131222 122213 122312 132212 221213 221312 231212 " +
  "112232 122132 122231 113222 123122 123221 223211 221132 221231 213212 223112 312131 " +
  "311222 321122 321221 312212 322112 322211 212123 212321 232121 111323 131123 131321 " +
  "112313 132113 132311 211313 231113 231311 112133 112331 132131 113123 113321 133121 " +
  "313121 211331 231131 213113 213311 213131 311123 311321 331121 312113 312311 332111 " +
  "314111 221411 431111 111224 111422 121124 121421 141122 141221 112214 112412 122114 " +
  "122411 142112 142211 241211 221114 413111 241112 134111 111242 121142 121241 114212 " +
  "124112 124211 411212 421112 421211 212141 214121 412121 111143 111341 131141 114113 " +
  "114311 411113 411311 113141 114131 311141 411131 211412 211214 211232 2331112"
).split(" ");
const START_B = 104;
const STOP = 106;

/**
 * Module widths (bar, space, bar, …) of a Code 128 set B barcode for printable ASCII
 * text, including the check symbol. Returns null for text it cannot encode.
 */
export function code128(text: string): number[] | null {
  if (
    !text ||
    [...text].some((c) => c.charCodeAt(0) < 32 || c.charCodeAt(0) > 126)
  )
    return null;
  const values = [START_B, ...[...text].map((c) => c.charCodeAt(0) - 32)];
  const check =
    values.reduce((sum, v, i) => sum + v * (i === 0 ? 1 : i), 0) % 103;
  return [...values, check, STOP].flatMap((v) => [...CODE128[v]].map(Number));
}

/** Bar positions for drawing: each bar's x and width, and the total width with margins. */
export function barcodeBars(widths: number[], quiet: number): { bars: { x: number; width: number }[]; width: number } {
  const bars: { x: number; width: number }[] = [];
  let x = quiet;
  widths.forEach((w, i) => {
    if (i % 2 === 0) bars.push({ x, width: w });
    x += w;
  });
  return { bars, width: x + quiet };
}

/** Arabic labels for payment methods on the receipt. */
export const METHOD_LABEL_AR: Record<string, string> = {
  cash: "نقداً",
  card: "بطاقة ائتمان",
  bank_transfer: "تحويل بنكي",
  on_account: "على الحساب",
};
