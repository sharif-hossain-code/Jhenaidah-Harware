import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { ProductBrowser } from "@/components/store/products";
import { isLang, localName, translator, type Lang } from "@/lib/i18n";
import { getCategories } from "@/lib/shop-server";

export async function generateMetadata({ params }: PageProps<"/[lang]/c/[slug]">): Promise<Metadata> {
  const { lang, slug } = await params;
  const l: Lang = isLang(lang) ? lang : "en";
  const category = (await getCategories())?.find((c) => c.slug === slug);
  if (!category) return { title: translator(l)("error.not_found") };
  const name = localName(l, category);
  return {
    title: name,
    description: `${name} · ${translator(l)("store.tagline")}`,
    alternates: { canonical: `/${l}/c/${slug}`, languages: { en: `/en/c/${slug}`, ar: `/ar/c/${slug}` } },
  };
}

async function Category({ params }: { params: PageProps<"/[lang]/c/[slug]">["params"] }) {
  const { lang, slug } = await params;
  const l: Lang = isLang(lang) ? lang : "en";
  const categories = await getCategories();
  const category = categories?.find((c) => c.slug === slug);
  if (!category) notFound();
  const parent = category.parent ? categories?.find((c) => c.slug === category.parent) : undefined;
  return (
    <>
      {parent ? (
        <nav aria-label="Breadcrumb" className="mb-2 text-sm text-muted">
          <a href={`/${l}/c/${parent.slug}`} className="hover:text-blue">
            {localName(l, parent)}
          </a>
        </nav>
      ) : null}
      <ProductBrowser lang={l} category={slug} title={localName(l, category)} />
    </>
  );
}

export default function CategoryPage({ params }: PageProps<"/[lang]/c/[slug]">) {
  return (
    <Suspense fallback={<p className="text-sm text-muted">…</p>}>
      <Category params={params} />
    </Suspense>
  );
}
