import { translator, type Lang } from "@/lib/i18n";
import type { StockLabel } from "@/lib/shop";
import { gaugeLevel } from "@/lib/yard";

/** One identical gauge on every tag: three bars, full, low or empty. */
export function StockTag({ lang, stock }: { lang: Lang; stock: StockLabel }) {
  const t = translator(lang);
  const level = gaugeLevel(stock);
  const fill = stock === "in_stock" ? "bg-success" : stock === "low_stock" ? "bg-gold" : "";
  return (
    <span className="inline-flex items-center gap-1.5 text-xs font-medium">
      <span aria-hidden className="flex gap-0.5">
        {[1, 2, 3].map((n) => (
          <span key={n} className={`h-2.5 w-1.5 ${n <= level ? fill : "bg-rule"}`} />
        ))}
      </span>
      <span className={stock === "out_of_stock" ? "text-danger" : stock === "low_stock" ? "text-navy" : "text-success"}>{t(`stock.${stock}`)}</span>
    </span>
  );
}
