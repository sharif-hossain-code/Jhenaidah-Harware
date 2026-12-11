/**
 * Search-as-you-type helpers for the shop header. Prices, stock and the product
 * matches themselves come from the backend (`/shop/products/?q=`); this file only
 * ranks categories already loaded, remembers the shopper's own recent searches in
 * their browser, and splits a label so the typed text can be highlighted.
 */

/** Lower-case, trim, fold Arabic letter variants so "اسمنت" finds "إسمنت". */
export function normalize(text: string): string {
  return text
    .toLocaleLowerCase()
    .normalize("NFKD")
    .replace(/[ً-ٰٕ]/g, "") // Arabic diacritics, and the hamza NFKD splits off alef
    .replace(/[آأإ]/g, "ا") // alef forms → bare alef
    .replace(/ة/g, "ه") // taa marbuta → haa
    .replace(/ى/g, "ي") // alef maqsura → yaa
    .replace(/[̀-ͯ]/g, "") // Latin accents
    .replace(/\s+/g, " ")
    .trim();
}

/**
 * How well `query` matches `label`: 3 at the start, 2 at the start of a word,
 * 1 anywhere inside, 0 not at all.
 */
export function matchRank(label: string, query: string): number {
  const l = normalize(label);
  const q = normalize(query);
  if (!q) return 0;
  const at = l.indexOf(q);
  if (at < 0) return 0;
  if (at === 0) return 3;
  return /[\s\-/&(]/.test(l[at - 1]) ? 2 : 1;
}

export type Named = { slug: string; name: string; name_ar: string; product_count?: number };

/** Categories whose English or Arabic name matches, best match first, at most `limit`. */
export function matchCategories<T extends Named>(categories: T[], query: string, limit = 3): T[] {
  if (normalize(query).length < 2) return [];
  return categories
    .map((c) => ({ c, rank: Math.max(matchRank(c.name, query), matchRank(c.name_ar, query)) }))
    .filter((m) => m.rank > 0)
    .sort((a, b) => b.rank - a.rank || (b.c.product_count ?? 0) - (a.c.product_count ?? 0) || a.c.name.localeCompare(b.c.name))
    .slice(0, limit)
    .map((m) => m.c);
}

/**
 * Split `label` into plain and matched parts for highlighting. Matching ignores
 * case; the parts keep the label's own spelling. Arabic folding is not applied
 * here (it would shift offsets), so a folded-only match simply shows unhighlighted.
 */
export function highlight(label: string, query: string): { text: string; match: boolean }[] {
  const q = query.trim();
  if (!q) return [{ text: label, match: false }];
  const at = label.toLocaleLowerCase().indexOf(q.toLocaleLowerCase());
  if (at < 0) return [{ text: label, match: false }];
  const parts = [
    { text: label.slice(0, at), match: false },
    { text: label.slice(at, at + q.length), match: true },
    { text: label.slice(at + q.length), match: false },
  ];
  return parts.filter((p) => p.text);
}

export const RECENT_KEY = "jh.recent-searches";
export const RECENT_LIMIT = 5;

/** The recent list with `term` moved to the front: trimmed, no case-duplicates, capped. */
export function withRecent(list: string[], term: string, limit = RECENT_LIMIT): string[] {
  const t = term.trim().replace(/\s+/g, " ");
  if (!t) return list;
  const key = normalize(t);
  return [t, ...list.filter((x) => normalize(x) !== key)].slice(0, limit);
}

/** Read recent searches from this browser. Never throws: private mode or bad data gives []. */
export function readRecent(storage: Pick<Storage, "getItem"> | undefined = globalThis.localStorage): string[] {
  try {
    const raw = storage?.getItem(RECENT_KEY);
    const parsed: unknown = raw ? JSON.parse(raw) : [];
    return Array.isArray(parsed) ? parsed.filter((x): x is string => typeof x === "string").slice(0, RECENT_LIMIT) : [];
  } catch {
    return [];
  }
}

export function writeRecent(list: string[], storage: Pick<Storage, "setItem" | "removeItem"> | undefined = globalThis.localStorage): void {
  try {
    if (list.length) storage?.setItem(RECENT_KEY, JSON.stringify(list));
    else storage?.removeItem(RECENT_KEY);
  } catch {
    // Storage full or blocked: recent searches are a convenience, not state.
  }
}
