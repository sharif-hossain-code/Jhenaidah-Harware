"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useEffect, useId, useMemo, useRef, useState, type KeyboardEvent, type PointerEvent as ReactPointerEvent } from "react";

import { api } from "@/lib/api";
import { localName, translator, type Lang } from "@/lib/i18n";
import { formatMoney, unitName, type ProductList, type ShopCategory, type StockLabel } from "@/lib/shop";
import { highlight, matchCategories, readRecent, withRecent, writeRecent } from "@/lib/suggest";
import { bayLetters } from "@/lib/yard";

import { StockTag } from "./stock-gauge";

/** Wait this long after the last keystroke before asking the server. */
const DEBOUNCE_MS = 150;
const MIN_CHARS = 2;

type Option =
  | { kind: "recent"; id: string; term: string }
  | {
      kind: "category";
      id: string;
      href: string;
      label: string;
      count: number;
      bay: string;
    }
  | {
      kind: "product";
      id: string;
      href: string;
      label: string;
      sub: string;
      price: string;
      stock: StockLabel;
      image: { url: string; alt: string } | null;
      bay: string;
    }
  | { kind: "all"; id: string; term: string; corrected: boolean }
  | { kind: "scope"; id: string; href: string; label: string; count: number };

function Marked({ text, query }: { text: string; query: string }) {
  return (
    <>
      {/* What the shopper typed stays plain; the rest of the suggestion is bold, so the eye
          lands on what the suggestion adds. */}
      {highlight(text, query).map((p, i) =>
        p.match ? (
          <span key={i} className="font-normal">
            {p.text}
          </span>
        ) : (
          <b key={i} className="font-bold">
            {p.text}
          </b>
        ),
      )}
    </>
  );
}

/**
 * The shop's search field with suggestions: recent searches when empty, then
 * matching categories and products (with price and stock from the server) as the
 * shopper types. Follows the ARIA combobox pattern: arrows move, Enter opens,
 * Escape closes; with nothing picked, Enter searches for the text as typed.
 */
export function SearchBox({
  lang,
  className = "",
  variant = "bar",
  initial = "",
}: {
  lang: Lang;
  className?: string;
  variant?: "bar" | "gate";
  /** The query already on screen, such as on the results page. */
  initial?: string;
}) {
  const gate = variant === "gate";
  const t = useMemo(() => translator(lang), [lang]);
  const router = useRouter();
  const id = useId();
  const listId = `${id}-list`;
  const inputRef = useRef<HTMLInputElement>(null);
  const boxRef = useRef<HTMLDivElement>(null);
  const [text, setText] = useState(initial);
  const [term, setTerm] = useState(initial.trim());
  const [open, setOpen] = useState(false);
  // The highlighted suggestion, by id, so it drops out by itself when the list changes.
  const [activeKey, setActiveKey] = useState<string | null>(null);
  const [recent, setRecent] = useState<string[]>([]);

  // Debounce the server query; the field itself updates on every key.
  useEffect(() => {
    const timer = window.setTimeout(() => setTerm(text.trim()), DEBOUNCE_MS);
    return () => window.clearTimeout(timer);
  }, [text]);

  const searching = term.length >= MIN_CHARS;
  const products = useQuery({
    queryKey: ["shop", "suggest", lang, term],
    queryFn: ({ signal }) =>
      api<ProductList>("/shop/products/", {
        params: { q: term, sort: "relevance", page_size: "6" },
        signal,
      }),
    enabled: open && searching,
    placeholderData: keepPreviousData,
    staleTime: 60_000,
  });
  // Same cache entry as the shop's category lists, so this costs no extra request.
  const categories = useQuery({
    queryKey: ["shop", "categories"],
    queryFn: () => api<ShopCategory[]>("/shop/categories/"),
    staleTime: 300_000,
  });
  const letters = useMemo(() => bayLetters(categories.data ?? []), [categories.data]);

  const options = useMemo<Option[]>(() => {
    if (!text.trim())
      return recent.map((r, i) => ({
        kind: "recent",
        id: `${id}-r${i}`,
        term: r,
      }));
    if (!searching) return [];
    const cats = matchCategories(categories.data ?? [], term).map<Option>((c, i) => ({
      kind: "category",
      id: `${id}-c${i}`,
      href: `/${lang}/c/${c.slug}`,
      label: localName(lang, c),
      count: c.product_count,
      bay: letters.get(c.slug) ?? "",
    }));
    const prods = (products.data?.results ?? []).map<Option>((p, i) => ({
      kind: "product",
      id: `${id}-p${i}`,
      href: `/${lang}/p/${p.slug}`,
      label: localName(lang, p),
      sub: [p.brand, p.category ? localName(lang, p.category) : null].filter(Boolean).join(" · "),
      price: p.price ? `${p.price_from ? `${t("suggest.from")} ` : ""}${formatMoney(lang, p.price, p.currency)} / ${unitName(lang, p.unit)}` : "",
      stock: p.stock,
      image: p.image,
      bay: p.category ? (letters.get(p.category.slug) ?? "") : "",
    }));
    // Nothing matched as typed: the server searched a corrected spelling instead.
    const fixed = products.data?.corrected_query ?? null;
    const query = fixed ?? term;
    // "cement in Cement (12)": narrow the search to a category that holds its results,
    // unless that category is already offered above.
    const offered = new Set(matchCategories(categories.data ?? [], term).map((c) => c.slug));
    const scopes = (products.data?.facets.categories ?? [])
      .filter((c) => !offered.has(c.slug))
      .slice(0, 2)
      .map<Option>((c, i) => ({
        kind: "scope",
        id: `${id}-s${i}`,
        href: `/${lang}/search?q=${encodeURIComponent(query)}&category=${encodeURIComponent(c.slug)}`,
        label: localName(lang, c),
        count: c.count,
      }));
    return [...cats, ...prods, { kind: "all", id: `${id}-all`, term: query, corrected: Boolean(fixed) }, ...scopes];
  }, [text, term, searching, recent, categories.data, products.data, lang, id, t, letters]);

  const active = activeKey ? options.findIndex((o) => o.id === activeKey) : -1;

  // Warm the page behind the highlighted suggestion, so choosing it opens at once.
  const activeHref = active >= 0 && "href" in options[active] ? options[active].href : null;
  useEffect(() => {
    if (activeHref) router.prefetch(activeHref);
  }, [activeHref, router]);

  // Close when focus or a click leaves the box.
  useEffect(() => {
    if (!open) return;
    function away(e: PointerEvent | FocusEvent) {
      if (e.target instanceof Node && !boxRef.current?.contains(e.target)) setOpen(false);
    }
    document.addEventListener("pointerdown", away);
    document.addEventListener("focusin", away);
    return () => {
      document.removeEventListener("pointerdown", away);
      document.removeEventListener("focusin", away);
    };
  }, [open]);

  function remember(value: string) {
    const next = withRecent(readRecent(), value);
    writeRecent(next);
    setRecent(next);
  }

  function searchFor(value: string) {
    const q = value.trim();
    if (q) remember(q);
    setOpen(false);
    setText(q);
    router.push(`/${lang}/search${q ? `?q=${encodeURIComponent(q)}` : ""}`);
  }

  function choose(option: Option) {
    if (option.kind === "recent" || option.kind === "all") return searchFor(option.term);
    if (option.kind === "scope") remember(text);
    else if (text.trim()) remember(text);
    setOpen(false);
    setText("");
    router.push(option.href);
  }

  function onKeyDown(e: KeyboardEvent<HTMLInputElement>) {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      if (!open) return setOpen(true);
      if (!options.length) return;
      // Cycle through the options and back to the field itself (-1).
      const step = e.key === "ArrowDown" ? 1 : -1;
      let next = active + step;
      if (next >= options.length) next = -1;
      if (next < -1) next = options.length - 1;
      setActiveKey(next < 0 ? null : options[next].id);
      return;
    }
    if (e.key === "Escape") {
      if (open) {
        e.preventDefault();
        setOpen(false);
      } else if (text) {
        e.preventDefault();
        setText("");
      }
      return;
    }
    if (e.key === "Enter" && open && active >= 0 && options[active]) {
      e.preventDefault();
      choose(options[active]);
    }
  }

  const showList = open && (options.length > 0 || (searching && products.isFetching));
  const activeId = showList && active >= 0 ? options[active]?.id : undefined;
  const firstProduct = options.findIndex((o) => o.kind === "product");
  const firstCategory = options.findIndex((o) => o.kind === "category");
  const noProducts = searching && products.data && products.data.results.length === 0 && !products.isFetching;
  // A highlighted recent search is copied into the field, so it can be edited before searching.
  const shown = showList && active >= 0 && options[active]?.kind === "recent" ? (options[active] as { term: string }).term : text;

  return (
    <>
      {/* Dims the page behind the open suggestions on larger screens, so they read as one layer. */}
      {showList ? <div aria-hidden className="pointer-events-none fixed inset-0 z-40 hidden bg-navy/20 sm:block" /> : null}
      <div ref={boxRef} className={`relative ${showList ? "z-50" : ""} ${className}`}>
        <form
          role="search"
          onSubmit={(e) => {
            e.preventDefault();
            searchFor(text);
          }}
          className="flex gap-2"
        >
          <label htmlFor={`${id}-input`} className="sr-only">
            {t("nav.search")}
          </label>
          <input
            ref={inputRef}
            id={`${id}-input`}
            type="search"
            role="combobox"
            aria-autocomplete="list"
            aria-expanded={showList}
            aria-controls={listId}
            aria-activedescendant={activeId}
            autoComplete="off"
            spellCheck={false}
            enterKeyHint="search"
            value={shown}
            placeholder={t("nav.search")}
            onChange={(e) => {
              setText(e.target.value);
              setOpen(true);
            }}
            onFocus={() => {
              setRecent(readRecent());
              setOpen(true);
            }}
            // The field keeps focus across page changes, so a click must reopen it too.
            onClick={() => setOpen(true)}
            onKeyDown={onKeyDown}
            className={
              gate
                ? "h-16 w-full rounded-md border-[3px] border-plate bg-white px-5 outline-offset-4 focus-visible:outline-[3px] focus-visible:outline-blue text-xl text-foreground placeholder:text-muted sm:h-[4.5rem] sm:text-2xl"
                : "h-11 w-full rounded-md border-0 bg-white px-3 text-base text-foreground sm:text-sm"
            }
          />
          <button
            type="submit"
            className={
              gate
                ? "h-16 shrink-0 rounded-md bg-blue px-6 text-lg font-bold text-white hover:bg-navy sm:h-[4.5rem] sm:px-10 sm:text-xl"
                : "h-11 shrink-0 rounded-md bg-blue px-4 text-sm font-semibold text-white hover:bg-blue/85"
            }
          >
            {t("nav.searchButton")}
          </button>
        </form>

        <div
          id={listId}
          role="listbox"
          aria-label={t("nav.search")}
          hidden={!showList}
          className={`absolute inset-x-0 top-full z-50 mt-1 max-h-[min(70vh,34rem)] overflow-y-auto bg-surface text-start text-foreground shadow-[0_0_0_1px_#9fb0c0,0_24px_48px_-16px_rgb(23_59_87/0.45)] ${gate ? "border-x-[3px] border-b-[3px] border-plate" : ""}`}
        >
          {options.map((o, i) => {
            const selected = i === active;
            const base = `flex w-full cursor-pointer items-center gap-3 px-3 text-start ${selected ? "bg-blue/10" : "hover:bg-background"}`;
            const heading =
              o.kind === "recent" && i === 0 ? (
                <GroupHeading
                  key={`${o.id}-h`}
                  label={t("suggest.recent")}
                  action={{
                    label: t("suggest.clearRecent"),
                    run: () => {
                      writeRecent([]);
                      setRecent([]);
                      inputRef.current?.focus();
                    },
                  }}
                />
              ) : i === firstCategory ? (
                <GroupHeading key={`${o.id}-h`} label={t("suggest.categories")} />
              ) : i === firstProduct ? (
                <GroupHeading key={`${o.id}-h`} label={t("suggest.products")} />
              ) : null;
            const props = {
              id: o.id,
              role: "option" as const,
              "aria-selected": selected,
              onPointerDown: (e: ReactPointerEvent) => e.preventDefault(), // keep focus in the field
              onClick: () => choose(o),
              onPointerMove: () => active !== i && setActiveKey(o.id),
            };
            return (
              <div key={o.id}>
                {heading}
                {o.kind === "recent" ? (
                  <div {...props} className={`${base} min-h-11 py-2 text-sm`}>
                    <ClockIcon />
                    <span className="truncate">{o.term}</span>
                  </div>
                ) : o.kind === "category" ? (
                  <div {...props} className={`${base} min-h-11 py-2 text-sm`}>
                    <Bay letter={o.bay} />
                    <span className="min-w-0 flex-1 truncate">
                      <Marked text={o.label} query={term} />
                    </span>
                    <span className="shrink-0 text-xs text-muted tabular-nums">{o.count}</span>
                  </div>
                ) : o.kind === "product" ? (
                  <div {...props} className={`${base} min-h-16 py-2`}>
                    <Thumb image={o.image} bay={o.bay} />
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-sm font-medium">
                        <Marked text={o.label} query={term} />
                      </span>
                      {o.sub ? <span className="block truncate text-xs text-muted">{o.sub}</span> : null}
                    </span>
                    <span className="shrink-0 text-end">
                      <span className="block text-lg font-extrabold leading-tight tabular-nums tracking-tight text-navy">{o.price}</span>
                      <StockTag lang={lang} stock={o.stock} />
                    </span>
                  </div>
                ) : o.kind === "all" ? (
                  <>
                    {noProducts ? <p className="px-3 py-3 text-sm text-muted">{t("suggest.none", { q: o.term })}</p> : null}
                    <div {...props} className={`${base} min-h-11 border-t border-border py-2 text-sm font-semibold text-blue`}>
                      {o.corrected ? t("suggest.didYouMean", { q: o.term }) : t("suggest.seeAll", { q: o.term })}
                    </div>
                  </>
                ) : (
                  // Indented under "See all results", like a sub-option of that search.
                  <div {...props} className={`${base} min-h-10 py-1.5 ps-8 text-sm`}>
                    <span className="min-w-0 flex-1 truncate italic text-foreground/80">{t("suggest.inCategory", { category: o.label })}</span>
                    <span className="shrink-0 text-xs text-muted tabular-nums">{o.count}</span>
                  </div>
                )}
              </div>
            );
          })}
          {searching && products.isFetching && !products.data ? (
            <p role="status" className="px-3 py-3 text-sm text-muted">
              {t("common.loading")}
            </p>
          ) : null}
        </div>
      </div>
    </>
  );
}

function GroupHeading({ label, action }: { label: string; action?: { label: string; run: () => void } }) {
  return (
    <div role="presentation" className="flex items-center justify-between px-3 pb-1 pt-3 text-xs font-semibold text-muted">
      <span>{label}</span>
      {action ? (
        <button
          type="button"
          tabIndex={-1}
          onPointerDown={(e) => e.preventDefault()}
          onClick={action.run}
          className="rounded px-1 font-medium text-blue hover:underline"
        >
          {action.label}
        </button>
      ) : null}
    </div>
  );
}

function Bay({ letter }: { letter: string }) {
  return (
    <span aria-hidden className="inline-flex h-7 min-w-7 shrink-0 items-center justify-center bg-plate px-1 text-xs font-extrabold text-white">
      {letter}
    </span>
  );
}

/** Product image, or its bay letter on tag stock until the shop has photos. */
function Thumb({ image, bay }: { image: { url: string; alt: string } | null; bay: string }) {
  return (
    <span className="relative flex h-12 w-12 shrink-0 items-center justify-center overflow-hidden bg-yard shadow-tag">
      {image ? (
        // eslint-disable-next-line @next/next/no-img-element -- small thumbnails from the shop's own media
        <img src={image.url} alt="" width={48} height={48} loading="lazy" decoding="async" className="h-full w-full object-cover" />
      ) : (
        <span aria-hidden className="text-xl font-extrabold text-plate/70">
          {bay}
        </span>
      )}
    </span>
  );
}

function ClockIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      width="16"
      height="16"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      className="shrink-0 text-muted"
      aria-hidden="true"
    >
      <circle cx="12" cy="12" r="9" />
      <path d="M12 7v5l3 2" />
    </svg>
  );
}
