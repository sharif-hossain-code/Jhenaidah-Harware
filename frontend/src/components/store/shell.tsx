"use client";

import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, type ReactNode } from "react";

import { switchLangPath, translator, type Lang } from "@/lib/i18n";
import { useCart, useShopAccount, useShopConfig } from "@/lib/shop";

import { SearchBox } from "./search-box";

const langLink = "inline-flex h-10 items-center rounded px-3 hover:bg-white/10";

/** The same page in the other language. Reads the URL, so it renders inside Suspense. */
function LanguageLink({ lang, other }: { lang: Lang; other: Lang }) {
  const pathname = usePathname();
  return (
    <Link href={switchLangPath(pathname, other)} hrefLang={other} lang={other} className={langLink}>
      {translator(lang)("nav.language")}
    </Link>
  );
}

/** The header's search, except on the home page where the search gate takes its place. */
function HeaderSearch({ lang }: { lang: Lang }) {
  const pathname = usePathname();
  const params = useSearchParams();
  if (pathname === `/${lang}` || pathname === `/${lang}/`) return null;
  // On the results page the field keeps the query being shown.
  const q = pathname === `/${lang}/search` ? (params.get("q") ?? "") : "";
  return <SearchBox key={q} lang={lang} initial={q} className="order-last w-full sm:order-none sm:w-auto sm:min-w-72 sm:flex-1" />;
}

/** The cart count, which gives a small bump when something is added. */
function CartCount({ count }: { count: number | undefined }) {
  const badge = useRef<HTMLSpanElement>(null);
  const previous = useRef<number | undefined>(undefined);

  useEffect(() => {
    const before = previous.current;
    previous.current = count;
    // Only a rise after the cart has loaded: not the first load, not a removal.
    if (before === undefined || count === undefined || count <= before) return;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    badge.current?.animate([{ transform: "scale(1)" }, { transform: "scale(1.15)" }, { transform: "scale(1)" }], {
      duration: 200,
      easing: "cubic-bezier(0.23, 1, 0.32, 1)",
    });
  }, [count]);

  return (
    <span ref={badge} data-testid="cart-count" className="ms-2 inline-block min-w-6 bg-navy px-1.5 py-0.5 text-center text-xs tabular-nums text-white">
      {count ?? 0}
    </span>
  );
}

export function StoreHeader({ lang }: { lang: Lang }) {
  const t = translator(lang);
  const cart = useCart();
  const account = useShopAccount();
  const other: Lang = lang === "ar" ? "en" : "ar";

  return (
    <header className="border-b-4 border-gold bg-plate text-white">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:start-2 focus:top-2 focus:rounded focus:bg-white focus:px-3 focus:py-1 focus:text-navy">
        {t("nav.skip")}
      </a>
      <div className="mx-auto flex min-h-16 max-w-6xl flex-wrap items-center gap-x-4 gap-y-3 px-4 py-3">
        <Link href={`/${lang}`} className="me-auto text-base font-extrabold leading-tight tracking-tight sm:text-lg">
          {t("store.name")}
        </Link>
        <Suspense fallback={null}>
          <HeaderSearch lang={lang} />
        </Suspense>
        <nav aria-label={t("nav.account")} className="flex items-center gap-1 text-sm">
          <Suspense
            fallback={
              <Link href={`/${other}`} hrefLang={other} lang={other} className={langLink}>
                {t("nav.language")}
              </Link>
            }
          >
            <LanguageLink lang={lang} other={other} />
          </Suspense>
          <Link href={`/${lang}/quick-order`} className="inline-flex h-10 items-center rounded px-3 hover:bg-white/10">
            {t("nav.quickOrder")}
          </Link>
          <Link href={`/${lang}/account`} className="inline-flex h-10 items-center rounded px-3 hover:bg-white/10">
            {account.data ? t("nav.account") : t("nav.signIn")}
          </Link>
          <Link href={`/${lang}/cart`} className="inline-flex h-10 items-center rounded bg-gold px-4 font-bold text-navy hover:bg-[#f0b847]">
            {t("nav.cart")}
            <CartCount count={cart.data?.item_count} />
          </Link>
        </nav>
      </div>
    </header>
  );
}

export function StoreFooter({ lang }: { lang: Lang }) {
  const t = translator(lang);
  const config = useShopConfig();
  return (
    <footer className="mt-16 border-t-4 border-gold bg-plate text-white">
      <div className="mx-auto grid max-w-6xl gap-6 px-4 py-8 text-sm sm:grid-cols-3">
        <div>
          <p className="font-extrabold">{t("store.name")}</p>
          <p className="mt-2 text-white/75">{t("footer.rights")}</p>
        </div>
        <div>
          <p className="font-bold">{t("footer.contact")}</p>
          {config.data ? (
            <ul className="mt-2 space-y-1 text-white/85">
              {config.data.contact_phone ? (
                <li>
                  <a href={`tel:${config.data.contact_phone.replace(/\s/g, "")}`} dir="ltr" className="hover:text-gold hover:underline">
                    {config.data.contact_phone}
                  </a>
                </li>
              ) : null}
              {config.data.contact_email ? (
                <li>
                  <a href={`mailto:${config.data.contact_email}`} className="hover:text-gold hover:underline">
                    {config.data.contact_email}
                  </a>
                </li>
              ) : null}
            </ul>
          ) : (
            // Room for the phone and email lines, so the footer does not grow when they arrive.
            <div aria-hidden className="mt-2 h-11" />
          )}
        </div>
        <ul className="space-y-1">
          <li>
            <Link href={`/${lang}/track`} className="text-white hover:text-gold hover:underline">
              {t("nav.track")}
            </Link>
          </li>
          <li>
            <Link href={`/${lang}/quick-order`} className="text-white hover:text-gold hover:underline">
              {t("nav.quickOrder")}
            </Link>
          </li>
          <li>
            <Link href={`/${lang}/search`} className="text-white hover:text-gold hover:underline">
              {t("products.all")}
            </Link>
          </li>
          <li>
            <Link href="/login" className="text-white/75 hover:text-gold hover:underline">
              {t("nav.staff")}
            </Link>
          </li>
        </ul>
      </div>
    </footer>
  );
}

export function StoreNotice({ tone = "info", children }: { tone?: "info" | "danger" | "success"; children: ReactNode }) {
  const styles =
    tone === "danger" ? "bg-danger/10 text-danger" : tone === "success" ? "bg-success/10 text-success" : "bg-blue/10 text-navy";
  return (
    <p role={tone === "danger" ? "alert" : "status"} className={`rounded-md px-3 py-2 text-sm ${styles}`}>
      {children}
    </p>
  );
}
