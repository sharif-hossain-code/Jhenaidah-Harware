import type { Metadata } from "next";

import { Checkout } from "@/components/store/checkout";
import { isLang, translator } from "@/lib/i18n";

export async function generateMetadata({ params }: PageProps<"/[lang]/checkout">): Promise<Metadata> {
  const { lang } = await params;
  return { title: translator(isLang(lang) ? lang : "en")("checkout.title"), robots: { index: false } };
}

export default async function CheckoutPage({ params }: PageProps<"/[lang]/checkout">) {
  const { lang } = await params;
  return <Checkout lang={isLang(lang) ? lang : "en"} />;
}
