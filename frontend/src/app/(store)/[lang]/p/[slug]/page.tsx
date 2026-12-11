import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { AddToCart } from "@/components/store/add-to-cart";
import { RecentlyViewed, RememberView } from "@/components/store/recently-viewed";
import { Recommended } from "@/components/store/recommended";
import { isLang, localName, translator, type Lang } from "@/lib/i18n";
import { formatPrice } from "@/lib/decimal";
import { getCategories, getProduct, siteUrl } from "@/lib/shop-server";
import { bayLetters } from "@/lib/yard";
import type { ProductDetail } from "@/lib/shop";

type Params = PageProps<"/[lang]/p/[slug]">["params"];

function description(lang: Lang, p: ProductDetail): string {
  const text = (lang === "ar" && p.description_ar ? p.description_ar : p.description) || translator(lang)("store.tagline");
  return text.length > 160 ? `${text.slice(0, 157)}…` : text;
}

export async function generateMetadata({ params }: { params: Params }): Promise<Metadata> {
  const { lang, slug } = await params;
  const l: Lang = isLang(lang) ? lang : "en";
  const product = await getProduct(slug);
  if (!product) return { title: translator(l)("product.notFound"), robots: { index: false } };
  const name = localName(l, product);
  return {
    title: name,
    description: description(l, product),
    alternates: { canonical: `/${l}/p/${slug}`, languages: { en: `/en/p/${slug}`, ar: `/ar/p/${slug}` } },
    openGraph: { title: name, description: description(l, product), images: product.images.slice(0, 1).map((i) => i.url) },
  };
}

/** schema.org Product data so search engines can show price and availability. */
function structuredData(lang: Lang, p: ProductDetail): string {
  const availability: Record<string, string> = {
    in_stock: "https://schema.org/InStock",
    low_stock: "https://schema.org/LimitedAvailability",
    out_of_stock: "https://schema.org/OutOfStock",
  };
  const data = {
    "@context": "https://schema.org",
    "@type": "Product",
    name: localName(lang, p),
    sku: p.variants[0]?.sku,
    description: description(lang, p),
    image: p.images.map((i) => i.url),
    brand: p.brand ? { "@type": "Brand", name: p.brand } : undefined,
    offers: p.price
      ? {
          "@type": "Offer",
          url: `${siteUrl()}/${lang}/p/${p.slug}`,
          priceCurrency: p.currency,
          price: formatPrice(p.price),
          availability: availability[p.stock],
        }
      : undefined,
  };
  // "<" is escaped so product text can never close the script tag.
  return JSON.stringify(data).replace(/</g, "\\u003c");
}

async function Product({ params }: { params: Params }) {
  const { lang, slug } = await params;
  const l: Lang = isLang(lang) ? lang : "en";
  const t = translator(l);
  const [product, categories] = await Promise.all([getProduct(slug), getCategories()]);
  if (!product) notFound();
  const bay = product.category ? (bayLetters(categories ?? []).get(product.category.slug) ?? "") : "";
  const name = localName(l, product);
  const text = l === "ar" && product.description_ar ? product.description_ar : product.description;
  return (
    <article className="space-y-6">
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: structuredData(l, product) }} />
      <RememberView item={{ slug: product.slug, name: product.name, name_ar: product.name_ar, image: product.images[0] ?? null }} />
      <nav aria-label="Breadcrumb" className="text-sm text-muted">
        <ol className="flex flex-wrap gap-1">
          <li>
            <Link href={`/${l}`} className="hover:text-blue">
              {t("nav.home")}
            </Link>
          </li>
          {product.breadcrumbs.map((b) => (
            <li key={b.slug} className="before:me-1 before:content-['/']">
              <Link href={`/${l}/c/${b.slug}`} className="hover:text-blue">
                {localName(l, b)}
              </Link>
            </li>
          ))}
        </ol>
      </nav>
      <div className="grid grid-cols-[minmax(0,1fr)] gap-6 md:grid-cols-2">
        <div className="tag-stock flex aspect-square items-center justify-center overflow-hidden">
          {product.images[0] ? (
            // eslint-disable-next-line @next/next/no-img-element -- product media is served from the backend's storage
            <img src={product.images[0].url} alt={product.images[0].alt} fetchPriority="high" decoding="async" className="h-full w-full object-contain" />
          ) : (
            // No photo yet: the bay plate stands in, not a made-up picture.
            <span aria-hidden className="flex h-2/5 w-2/5 items-center justify-center border-b-[6px] border-gold bg-plate text-8xl font-extrabold text-white">
              {bay || name.slice(0, 1)}
            </span>
          )}
        </div>
        <div className="space-y-4">
          <div>
            {product.brand ? <p className="text-sm text-muted">{product.brand}</p> : null}
            <h1 className="text-3xl font-extrabold leading-tight tracking-tight text-navy text-balance">{name}</h1>
            <p className="mt-1 font-mono text-xs text-muted" dir="ltr">
              {product.variants.length === 1 ? product.variants[0].sku : null}
            </p>
          </div>
          <AddToCart lang={l} product={product} />
          {product.warranty_months > 0 ? <p className="text-sm">{t("product.warranty", { months: product.warranty_months })}</p> : null}
        </div>
      </div>
      {text ? (
        <section aria-labelledby="desc" className="tag-stock p-5">
          <h2 id="desc" className="mb-2 font-semibold">
            {t("product.description")}
          </h2>
          <p className="whitespace-pre-line text-sm">{text}</p>
        </section>
      ) : null}
      {product.specifications.length > 0 ? (
        <section aria-labelledby="specs" className="tag-stock p-5">
          <h2 id="specs" className="mb-2 font-semibold">
            {t("product.specifications")}
          </h2>
          <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-6 gap-y-1 text-sm">
            {product.specifications.map((s) => (
              <div key={s.name} className="contents">
                <dt className="text-muted">{l === "ar" && s.name_ar ? s.name_ar : s.name}</dt>
                <dd>{l === "ar" && s.value_ar ? s.value_ar : s.value}</dd>
              </div>
            ))}
          </dl>
        </section>
      ) : null}
      <Recommended lang={l} product={product.slug} />
      <RecentlyViewed lang={l} exclude={product.slug} />
    </article>
  );
}

export default function ProductPage({ params }: PageProps<"/[lang]/p/[slug]">) {
  return (
    <Suspense fallback={<p className="text-sm text-muted">…</p>}>
      <Product params={params} />
    </Suspense>
  );
}
