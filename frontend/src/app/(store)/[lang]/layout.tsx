import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { StoreFooter, StoreHeader } from "@/components/store/shell";
import { dirOf, isLang, LANGS, translator } from "@/lib/i18n";

export function generateStaticParams() {
  return LANGS.map((lang) => ({ lang }));
}

export async function generateMetadata({ params }: LayoutProps<"/[lang]">): Promise<Metadata> {
  const { lang } = await params;
  if (!isLang(lang)) return {};
  const t = translator(lang);
  return {
    title: { default: t("store.name"), template: `%s | ${t("store.name")}` },
    description: t("store.tagline"),
    alternates: { languages: { en: "/en", ar: "/ar" } },
    openGraph: { siteName: t("store.name"), locale: lang === "ar" ? "ar_QA" : "en_QA", type: "website" },
  };
}

export default async function StoreLayout({ children, params }: LayoutProps<"/[lang]">) {
  const { lang } = await params;
  if (!isLang(lang)) notFound();
  // The root <html> element is shared with the ERP, so the language and direction
  // are set on the storefront's own wrapper (screen readers and the browser honour both).
  return (
    <div lang={lang} dir={dirOf(lang)} className="yard flex min-h-full flex-1 flex-col">
      <StoreHeader lang={lang} />
      <main id="main" className="mx-auto w-full max-w-6xl flex-1 px-4 py-6">
        {children}
      </main>
      <StoreFooter lang={lang} />
    </div>
  );
}
