"use client";

import { useEffect, useEffectEvent, useId, useRef, type ReactNode } from "react";

/**
 * Open dialogs, oldest first. Only the last one answers Escape, so closing the
 * manager approval on top of Payment does not also close Payment (and throw away
 * the payments already entered).
 */
const openDialogs: symbol[] = [];

/** A modal panel. Escape or the close button dismisses it; focus moves inside and back out. */
export function Dialog({
  title,
  onClose,
  children,
  wide = false,
}: {
  title: string;
  onClose: () => void;
  children: ReactNode;
  wide?: boolean;
}) {
  const id = useId();
  const panel = useRef<HTMLDivElement>(null);
  const close = useEffectEvent(onClose);
  useEffect(() => {
    const token = Symbol("dialog");
    openDialogs.push(token);
    const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const first = panel.current?.querySelector<HTMLElement>("input, select, textarea, button:not([data-close])");
    first?.focus();
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape" && openDialogs.at(-1) === token) {
        e.preventDefault();
        close();
      }
    }
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      openDialogs.splice(openDialogs.indexOf(token), 1);
      // Give focus back to what opened the dialog, so the keyboard (and the
      // barcode scanner) is not left talking to the page body.
      if (opener?.isConnected) opener.focus();
    };
  }, []);
  return (
    <div className="fixed inset-0 z-40 flex items-end justify-center bg-navy/40 p-0 sm:items-center sm:p-4">
      <div
        ref={panel}
        role="dialog"
        aria-modal="true"
        aria-labelledby={id}
        className={`max-h-[92vh] w-full overflow-y-auto rounded-t-xl bg-surface p-5 shadow-xl sm:rounded-xl ${wide ? "sm:max-w-2xl" : "sm:max-w-md"}`}
      >
        <div className="mb-4 flex items-center justify-between gap-4">
          <h2 id={id} className="text-lg font-semibold text-navy">
            {title}
          </h2>
          <button data-close type="button" onClick={onClose} className="rounded-md px-2 py-1 text-sm text-muted hover:bg-background" aria-label="Close">
            ✕
          </button>
        </div>
        {children}
      </div>
    </div>
  );
}
