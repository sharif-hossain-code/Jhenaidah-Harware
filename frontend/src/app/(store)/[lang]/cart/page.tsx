import type { Metadata } from "next";

import { CartView } from "@/components/store/cart";
import { isLang, translator } from "@/lib/i18n";

export async function generateMetadata({ params }: PageProps<"/[lang]/cart">): Promise<Metadata> {
  const { lang } = await params;
  return { title: translator(isLang(lang) ? lang : "en")("cart.title"), robots: { index: false } };
}

export default async function CartPage({ params }: PageProps<"/[lang]/cart">) {
  const { lang } = await params;
  return <CartView lang={isLang(lang) ? lang : "en"} />;
}
