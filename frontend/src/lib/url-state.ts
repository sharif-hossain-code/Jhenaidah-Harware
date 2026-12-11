"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

/**
 * List screens keep their filters and page number in the address bar, so reloading,
 * going back from a record or sharing a link shows the same list. Values equal to
 * their default are left out of the URL to keep it short.
 *
 * Several setters called in one event (a filter change plus "back to page 1") are
 * merged into a single `router.replace`, so neither overwrites the other.
 */

let pending: URLSearchParams | null = null;

export function nextQuery(current: string, key: string, value: string, fallback: string): string {
  const params = new URLSearchParams(current);
  // The default is left out. "All" (empty) on a list whose default is a filter is kept as
  // `?status=`, or reading the URL back would give the default again.
  if (value === fallback) params.delete(key);
  else params.set(key, value);
  return params.toString();
}

function useWrite() {
  const router = useRouter();
  const pathname = usePathname();
  return useCallback(
    (key: string, value: string, fallback: string) => {
      if (!pending) {
        pending = new URLSearchParams(window.location.search);
        queueMicrotask(() => {
          const qs = pending?.toString() ?? "";
          pending = null;
          router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
        });
      }
      const merged = nextQuery(pending.toString(), key, value, fallback);
      pending = new URLSearchParams(merged);
    },
    [router, pathname],
  );
}

/** A text filter (select, date) kept in the URL. Works like `useState`. */
export function useUrlState(key: string, fallback = ""): [string, (value: string) => void] {
  const value = useSearchParams().get(key) ?? fallback;
  const write = useWrite();
  const set = useCallback((next: string) => write(key, next, fallback), [write, key, fallback]);
  return [value, set];
}

/** The list's page number, 1 by default. */
export function useUrlPage(key = "page"): [number, (page: number) => void] {
  const raw = Number(useSearchParams().get(key));
  const page = Number.isInteger(raw) && raw > 0 ? raw : 1;
  const write = useWrite();
  const set = useCallback((next: number) => write(key, String(next), "1"), [write, key]);
  return [page, set];
}

/** A yes/no filter (checkbox) kept in the URL as `1`. */
export function useUrlFlag(key: string): [boolean, (on: boolean) => void] {
  const on = useSearchParams().get(key) === "1";
  const write = useWrite();
  const set = useCallback((next: boolean) => write(key, next ? "1" : "", ""), [write, key]);
  return [on, set];
}

/**
 * A typed field (search box). The field keeps its own state so typing never waits on
 * the router; the URL follows 300 ms after the last key. Back and forward still
 * restore the text, because a URL change the field did not make replaces it.
 */
export function useUrlText(key: string, delay = 300): [string, (value: string) => void] {
  const fromUrl = useSearchParams().get(key) ?? "";
  const [text, setText] = useState(fromUrl);
  // The last value this field put in the URL (or found there).
  const [written, setWritten] = useState(fromUrl);
  const write = useWrite();

  // Back/forward (or a link) changed the URL: show what it now says.
  const [seen, setSeen] = useState(fromUrl);
  if (seen !== fromUrl) {
    setSeen(fromUrl);
    if (fromUrl !== written) {
      setWritten(fromUrl);
      setText(fromUrl);
    }
  }

  useEffect(() => {
    if (text === written) return;
    const timer = window.setTimeout(() => {
      setWritten(text);
      write(key, text, "");
    }, delay);
    return () => window.clearTimeout(timer);
  }, [text, written, key, delay, write]);

  return [text, setText];
}
