"use client";

import { useEffect, useRef } from "react";

import { Button } from "@/components/ui";
import { ApiError } from "@/lib/api";

const PAGE_SIZE = 50;

export function lastPage(count: number): number {
  return Math.max(1, Math.ceil(count / PAGE_SIZE));
}

type PagedQuery = { error: unknown; data?: { count: number }; isPlaceholderData: boolean };

/**
 * A page number from an old link (or after records went away) can be past the end, and the
 * API answers 404 "Invalid page.". Load page 1 to learn the count, then move to the last page.
 */
export function usePageInRange(query: PagedQuery, page: number, setPage: (page: number) => void) {
  const toLast = useRef(false);
  const outOfRange = page > 1 && query.error instanceof ApiError && query.error.status === 404;
  const count = page === 1 && !query.isPlaceholderData ? query.data?.count : undefined;

  useEffect(() => {
    if (!outOfRange) return;
    toLast.current = true;
    setPage(1);
  }, [outOfRange, setPage]);

  useEffect(() => {
    if (!toLast.current || count === undefined) return;
    toLast.current = false;
    if (lastPage(count) > 1) setPage(lastPage(count));
  }, [count, setPage]);
}

export function Pager({ page, count, onChange }: { page: number; count: number; onChange: (page: number) => void }) {
  const pages = lastPage(count);
  if (pages <= 1) return <p className="mt-3 text-xs text-muted">{count} total</p>;
  return (
    <div className="mt-3 flex items-center justify-between text-sm text-muted">
      <span>
        Page {page} of {pages} · {count} total
      </span>
      <span className="flex gap-2">
        <Button variant="secondary" disabled={page <= 1} onClick={() => onChange(page - 1)}>
          Previous
        </Button>
        <Button variant="secondary" disabled={page >= pages} onClick={() => onChange(page + 1)}>
          Next
        </Button>
      </span>
    </div>
  );
}
