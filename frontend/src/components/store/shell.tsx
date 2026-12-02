"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { Suspense, useState, type FormEvent, type ReactNode } from "react";

import { switchLangPath, translator, type Lang } from "@/lib/i18n";
import { useCart, useShopAccount, useShopConfig } from "@/lib/shop";

const langLink = "rounded px-2 py-1.5 hover:bg-white/10";

/** The same page in the other language. Reads the URL, so it renders inside Suspense. */
function LanguageLink({ lang, other }: { lang: Lang; other: Lang }) {
  const pathname = usePathname();
  return (
    <Link href={switchLangPath(pathname, other)} hrefLang={other} lang={other} className={langLink}>
      {translator(lang)("nav.language")}
    </Link>
  );
}

export function StoreHeader({ lang }: { lang: Lang }) {
  const t = translator(lang);
  const router = useRouter();
  const cart = useCart();
  const account = useShopAccount();
  const [q, setQ] = useState("");
  const other: Lang = lang === "ar" ? "en" : "ar";
  const count = cart.data?.item_count ?? 0;

  function search(e: FormEvent) {
    e.preventDefault();
    const text = q.trim();
    router.push(`/${lang}/search${text ? `?q=${encodeURIComponent(text)}` : ""}`);
  }

  return (
    <header className="bg-navy text-white">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:start-2 focus:top-2 focus:rounded focus:bg-white focus:px-3 focus:py-1 focus:text-navy">
        {t("nav.skip")}
      </a>
      <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-4 gap-y-3 px-4 py-3">
        <Link href={`/${lang}`} className="me-auto text-base font-bold leading-tight sm:text-lg">
          {t("store.name")}
        </Link>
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
          <Link href={`/${lang}/account`} className="rounded px-2 py-1.5 hover:bg-white/10">
            {account.data ? t("nav.account") : t("nav.signIn")}
          </Link>
          <Link href={`/${lang}/cart`} className="rounded bg-gold px-3 py-1.5 font-semibold text-navy hover:opacity-90">
            {t("nav.cart")}
            <span data-testid="cart-count" className="ms-1.5 inline-block min-w-5 rounded-full bg-navy px-1.5 text-center text-xs text-white">
              {count}
            </span>
          </Link>
        </nav>
        <form role="search" onSubmit={search} className="flex w-full gap-2 sm:w-auto sm:min-w-80 sm:flex-1 lg:order-none">
          <label htmlFor="store-search" className="sr-only">
            {t("nav.search")}
          </label>
          <input
            id="store-search"
            type="search"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder={t("nav.search")}
            className="w-full rounded-md border-0 bg-white px-3 py-2 text-sm text-foreground"
          />
          <button type="submit" className="rounded-md bg-blue px-3 py-2 text-sm font-medium hover:bg-blue/80">
            {t("nav.searchButton")}
          </button>
        </form>
      </div>
    </header>
  );
}

export function StoreFooter({ lang }: { lang: Lang }) {
  const t = translator(lang);
  const config = useShopConfig();
  return (
    <footer className="mt-12 border-t border-border bg-surface">
      <div className="mx-auto grid max-w-6xl gap-6 px-4 py-8 text-sm sm:grid-cols-3">
        <div>
          <p className="font-semibold text-navy">{t("store.name")}</p>
          <p className="mt-2 text-muted">{t("footer.rights")}</p>
        </div>
        <div>
          <p className="font-semibold">{t("footer.contact")}</p>
          {config.data ? (
            <ul className="mt-2 space-y-1 text-muted">
              {config.data.contact_phone ? (
                <li>
                  <a href={`tel:${config.data.contact_phone.replace(/\s/g, "")}`} dir="ltr" className="hover:text-blue">
                    {config.data.contact_phone}
                  </a>
                </li>
              ) : null}
              {config.data.contact_email ? (
                <li>
                  <a href={`mailto:${config.data.contact_email}`} className="hover:text-blue">
                    {config.data.contact_email}
                  </a>
                </li>
              ) : null}
            </ul>
          ) : null}
        </div>
        <ul className="space-y-1">
          <li>
            <Link href={`/${lang}/track`} className="text-blue hover:underline">
              {t("nav.track")}
            </Link>
          </li>
          <li>
            <Link href={`/${lang}/search`} className="text-blue hover:underline">
              {t("products.all")}
            </Link>
          </li>
          <li>
            <Link href="/login" className="text-muted hover:underline">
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
