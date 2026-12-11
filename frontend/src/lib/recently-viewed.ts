/**
 * Products the shopper looked at, newest first, kept in this browser only. No prices are
 * stored: a remembered price could be out of date, and prices come from the server.
 */
export type Viewed = {
  slug: string;
  name: string;
  name_ar: string;
  image: { url: string; alt: string } | null;
};

export const VIEWED_KEY = "jh.viewed";
export const VIEWED_LIMIT = 8;

export function withViewed(list: Viewed[], item: Viewed, limit = VIEWED_LIMIT): Viewed[] {
  return [item, ...list.filter((v) => v.slug !== item.slug)].slice(0, limit);
}

export function parseViewed(raw: string | null): Viewed[] {
  if (!raw) return [];
  try {
    const data: unknown = JSON.parse(raw);
    if (!Array.isArray(data)) return [];
    return data
      .filter((v): v is Viewed => typeof v === "object" && v !== null && typeof (v as Viewed).slug === "string" && typeof (v as Viewed).name === "string")
      .map((v) => ({
        slug: v.slug,
        name: v.name,
        name_ar: typeof v.name_ar === "string" ? v.name_ar : "",
        image: v.image && typeof v.image.url === "string" ? { url: v.image.url, alt: String(v.image.alt ?? "") } : null,
      }))
      .slice(0, VIEWED_LIMIT);
  } catch {
    return [];
  }
}
