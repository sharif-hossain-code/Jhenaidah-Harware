/**
 * The shop is laid out as the merchant's yard: each top-level category is a lettered
 * bay (A, B, C…) in the order the backend lists them, and a sub-category belongs to
 * its top-level bay. The letters are wayfinding in this site only; they do not
 * claim a location in the physical yard.
 */

type Cat = { slug: string; parent: string | null };

const LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ"; // no I or O: they read as 1 and 0 on a plate

/** Letter for the n-th bay: A…Z (skipping I and O), then AA, AB… */
export function bayLetter(index: number): string {
  if (index < LETTERS.length) return LETTERS[index];
  return bayLetter(Math.floor(index / LETTERS.length) - 1) + LETTERS[index % LETTERS.length];
}

/** Each category's top-level ancestor (itself when it is top level). Survives loops and gaps. */
export function topLevel(categories: Cat[]): Map<string, string> {
  const bySlug = new Map(categories.map((c) => [c.slug, c]));
  const out = new Map<string, string>();
  for (const c of categories) {
    let node: Cat | undefined = c;
    const seen = new Set<string>();
    while (node?.parent && bySlug.has(node.parent) && !seen.has(node.slug)) {
      seen.add(node.slug);
      node = bySlug.get(node.parent);
    }
    out.set(c.slug, node?.slug ?? c.slug);
  }
  return out;
}

/** Bay letter for every category slug, sub-categories sharing their bay's letter. */
export function bayLetters(categories: Cat[]): Map<string, string> {
  const roots = categories.filter((c) => c.parent === null || !categories.some((p) => p.slug === c.parent));
  const letterOf = new Map(roots.map((c, i) => [c.slug, bayLetter(i)]));
  const top = topLevel(categories);
  return new Map(categories.map((c) => [c.slug, letterOf.get(top.get(c.slug) ?? c.slug) ?? ""]));
}

/** How full the stock gauge reads for a stock label: one identical gauge on every tag. */
export function gaugeLevel(stock: "in_stock" | "low_stock" | "out_of_stock"): 0 | 1 | 3 {
  return stock === "in_stock" ? 3 : stock === "low_stock" ? 1 : 0;
}

export type LoadStop = { key: "placed" | "paid" | "prepared" | "ready" | "onTheWay" | "delivered" | "collected"; state: "done" | "current" | "todo" | "problem" };

type OrderLike = {
  status: "pending_payment" | "confirmed" | "completed" | "cancelled" | "expired";
  payment_status: "unpaid" | "paid" | "refund_pending" | "refunded";
  fulfilment_status: "unfulfilled" | "partially_fulfilled" | "ready_for_pickup" | "fulfilled" | "not_required";
  fulfilment_method: "delivery" | "pickup";
  deliveries?: { status: "planned" | "scheduled" | "out_for_delivery" | "delivered" | "failed" }[];
};

/**
 * The order's journey from yard to site as one line of stops. The line stops short
 * (`stopped`) when the order was cancelled or expired; a failed drop marks the road
 * stop as a problem rather than pretending it moved on.
 */
export function loadLine(order: OrderLike): { stops: LoadStop[]; stopped: boolean } {
  const drops = order.deliveries ?? [];
  const f = order.fulfilment_status;
  const paid = order.payment_status !== "unpaid";
  const handed = f === "fulfilled" || order.status === "completed";
  const keys: LoadStop["key"][] =
    order.fulfilment_method === "pickup" ? ["placed", "paid", "ready", "collected"] : ["placed", "paid", "prepared", "onTheWay", "delivered"];
  const done: Record<LoadStop["key"], boolean> = {
    placed: true,
    paid,
    prepared: handed || f === "partially_fulfilled" || drops.some((d) => d.status !== "planned"),
    ready: handed || f === "ready_for_pickup",
    onTheWay: handed || drops.some((d) => d.status === "out_for_delivery" || d.status === "delivered"),
    delivered: handed,
    collected: handed,
  };
  const stopped = order.status === "cancelled" || order.status === "expired";
  const failed = drops.some((d) => d.status === "failed") && !handed;
  let current = false;
  const stops = keys.map<LoadStop>((key) => {
    if (done[key]) return { key, state: "done" };
    if (stopped || current) return { key, state: "todo" };
    current = true;
    return { key, state: failed && key === "onTheWay" ? "problem" : "current" };
  });
  return { stops, stopped };
}
