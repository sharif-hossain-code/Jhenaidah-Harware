import type { Metadata } from "next";

import { QuickOrder } from "@/components/store/trade";
import { isLang, translator } from "@/lib/i18n";

export async function generateMetadata({ params }: PageProps<"/[lang]/quick-order">): Promise<Metadata> {
  const { lang } = await params;
  return { title: translator(isLang(lang) ? lang : "en")("quick.title"), robots: { index: false } };
}

export default async function QuickOrderPage({ params }: PageProps<"/[lang]/quick-order">) {
  const { lang } = await params;
  return <QuickOrder lang={isLang(lang) ? lang : "en"} />;
}
