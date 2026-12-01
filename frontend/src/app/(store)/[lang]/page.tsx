import { StoreHome } from "@/components/store/products";
import { isLang } from "@/lib/i18n";

export default async function StoreHomePage({ params }: PageProps<"/[lang]">) {
  const { lang } = await params;
  return <StoreHome lang={isLang(lang) ? lang : "en"} />;
}
