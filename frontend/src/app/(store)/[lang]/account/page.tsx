import type { Metadata } from "next";
import { Suspense } from "react";

import { AccountPage } from "@/components/store/account";
import { isLang, translator } from "@/lib/i18n";

export async function generateMetadata({ params }: PageProps<"/[lang]/account">): Promise<Metadata> {
  const { lang } = await params;
  return { title: translator(isLang(lang) ? lang : "en")("account.title"), robots: { index: false } };
}

export default async function Account({ params }: PageProps<"/[lang]/account">) {
  const { lang } = await params;
  const l = isLang(lang) ? lang : "en";
  return (
    <Suspense fallback={<p className="text-sm text-muted">{translator(l)("common.loading")}</p>}>
      <AccountPage lang={l} />
    </Suspense>
  );
}
