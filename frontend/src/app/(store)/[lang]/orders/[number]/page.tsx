import type { Metadata } from "next";
import { Suspense } from "react";

import { OrderView } from "@/components/store/order";
import { isLang } from "@/lib/i18n";

export const metadata: Metadata = { robots: { index: false, follow: false } };

async function Order({ params }: { params: PageProps<"/[lang]/orders/[number]">["params"] }) {
  const { lang, number } = await params;
  return <OrderView lang={isLang(lang) ? lang : "en"} number={decodeURIComponent(number)} />;
}

export default function OrderPage({ params }: PageProps<"/[lang]/orders/[number]">) {
  return (
    <Suspense fallback={<p className="text-sm text-muted">…</p>}>
      <Order params={params} />
    </Suspense>
  );
}
