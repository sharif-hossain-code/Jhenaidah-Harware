import type { Metadata } from "next";

import { TrackOrder } from "@/components/store/track";
import { isLang, translator } from "@/lib/i18n";

export async function generateMetadata({ params }: PageProps<"/[lang]/track">): Promise<Metadata> {
  const { lang } = await params;
  return { title: translator(isLang(lang) ? lang : "en")("track.title") };
}

export default async function TrackPage({ params }: PageProps<"/[lang]/track">) {
  const { lang } = await params;
  return <TrackOrder lang={isLang(lang) ? lang : "en"} />;
}
