import { renderHook } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { ApiError } from "@/lib/api";

import { lastPage, usePageInRange } from "./pager";

const invalidPage = new ApiError(404, { code: "not_found", message: "Invalid page.", details: null });

describe("usePageInRange", () => {
  it("goes to page 1, then to the last page once the count is known", () => {
    const setPage = vi.fn();
    const { rerender } = renderHook(({ query, page }) => usePageInRange(query, page, setPage), {
      initialProps: { page: 9, query: { error: invalidPage as unknown, data: undefined as { count: number } | undefined, isPlaceholderData: false } },
    });
    expect(setPage).toHaveBeenLastCalledWith(1);

    // Page 1 arrives with 120 rows: 3 pages of 50.
    rerender({ page: 1, query: { error: null, data: { count: 120 }, isPlaceholderData: false } });
    expect(setPage).toHaveBeenLastCalledWith(3);
    expect(setPage).toHaveBeenCalledTimes(2);
  });

  it("stays on page 1 when everything fits on it", () => {
    const setPage = vi.fn();
    const { rerender } = renderHook(({ query, page }) => usePageInRange(query, page, setPage), {
      initialProps: { page: 4, query: { error: invalidPage as unknown, data: undefined as { count: number } | undefined, isPlaceholderData: false } },
    });
    rerender({ page: 1, query: { error: null, data: { count: 12 }, isPlaceholderData: false } });
    expect(setPage).toHaveBeenCalledTimes(1);
    expect(setPage).toHaveBeenCalledWith(1);
  });

  it("leaves other errors and ordinary page changes alone", () => {
    const setPage = vi.fn();
    const forbidden = new ApiError(403, { code: "permission_denied", message: "No.", details: null });
    const { rerender } = renderHook(({ query, page }) => usePageInRange(query, page, setPage), {
      initialProps: { page: 2, query: { error: forbidden as unknown, data: undefined as { count: number } | undefined, isPlaceholderData: false } },
    });
    rerender({ page: 1, query: { error: null, data: { count: 500 }, isPlaceholderData: false } });
    expect(setPage).not.toHaveBeenCalled();
  });
});

describe("lastPage", () => {
  it("counts pages of 50, at least one", () => {
    expect(lastPage(0)).toBe(1);
    expect(lastPage(50)).toBe(1);
    expect(lastPage(51)).toBe(2);
  });
});
