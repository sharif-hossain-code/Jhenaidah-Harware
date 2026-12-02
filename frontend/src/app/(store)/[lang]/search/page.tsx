import type { Metadata } from "next";
import { Suspense } from "react";

import { ProductBrowser } from "@/components/store/products";
import { isLang, translator } from "@/lib/i18n";

export async function generateMetadata({ params }: PageProps<"/[lang]/search">): Promise<Metadata> {
  const { lang } = await params;
  const t = translator(isLang(lang) ? lang : "en");
  // Result pages are not indexed; categories and products are.
  return { title: t("search.title"), robots: { index: false, follow: true } };
}

export default async function SearchPage({ params }: PageProps<"/[lang]/search">) {
  const { lang } = await params;
  const l = isLang(lang) ? lang : "en";
  return (
    <Suspense fallback={<p className="text-sm text-muted">{translator(l)("common.loading")}</p>}>
      <ProductBrowser lang={l} />
    </Suspense>
  );
}
