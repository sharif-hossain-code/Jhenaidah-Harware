"use client";

import Link from "next/link";
import { useEffect, useMemo, useSyncExternalStore } from "react";

import { localName, translator, type Lang } from "@/lib/i18n";
import { parseViewed, VIEWED_KEY, withViewed, type Viewed } from "@/lib/recently-viewed";

const CHANGED = "jh-viewed-changed";

function subscribe(onChange: () => void) {
  window.addEventListener("storage", onChange);
  window.addEventListener(CHANGED, onChange);
  return () => {
    window.removeEventListener("storage", onChange);
    window.removeEventListener(CHANGED, onChange);
  };
}

function read(): string {
  try {
    return window.localStorage.getItem(VIEWED_KEY) ?? "";
  } catch {
    return "";
  }
}

/** Notes the product being viewed. Renders nothing. */
export function RememberView({ item }: { item: Viewed }) {
  const { slug, name, name_ar, image } = item;
  const url = image?.url;
  const alt = image?.alt;
  useEffect(() => {
    try {
      const next = withViewed(parseViewed(read()), {
        slug,
        name,
        name_ar,
        image: url ? { url, alt: alt ?? "" } : null,
      });
      window.localStorage.setItem(VIEWED_KEY, JSON.stringify(next));
      window.dispatchEvent(new Event(CHANGED));
    } catch {
      // Private mode or full storage: just don't remember.
    }
  }, [slug, name, name_ar, url, alt]);
  return null;
}

/** A row of products the shopper looked at recently, without prices. Hidden when there are none. */
export function RecentlyViewed({ lang, exclude }: { lang: Lang; exclude?: string }) {
  const t = translator(lang);
  const raw = useSyncExternalStore(subscribe, read, () => "");
  const items = useMemo(() => parseViewed(raw).filter((v) => v.slug !== exclude), [raw, exclude]);
  if (items.length === 0) return null;
  return (
    <section aria-labelledby="recently-viewed" className="space-y-3">
      <h2 id="recently-viewed" className="text-lg font-bold text-navy">
        {t("viewed.title")}
      </h2>
      <ul className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-6">
        {items.slice(0, 6).map((v) => {
          const name = localName(lang, v);
          return (
            <li key={v.slug}>
              <Link
                href={`/${lang}/p/${v.slug}`}
                className="group flex h-full flex-col bg-surface shadow-tag transition-shadow duration-200 ease-out hover:shadow-lift"
              >
                <span className="flex aspect-square items-center justify-center overflow-hidden bg-background">
                  {v.image ? (
                    // eslint-disable-next-line @next/next/no-img-element -- product media is served from the backend's storage
                    <img src={v.image.url} alt="" loading="lazy" decoding="async" className="h-full w-full object-contain" />
                  ) : (
                    <span aria-hidden className="text-3xl font-extrabold text-navy/30">
                      {name.slice(0, 1)}
                    </span>
                  )}
                </span>
                <span className="line-clamp-2 p-2 text-sm font-medium group-hover:text-blue">{name}</span>
              </Link>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
