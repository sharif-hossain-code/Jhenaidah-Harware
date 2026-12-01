"use client";

import Link from "next/link";
import { useEffect, type ReactNode } from "react";

import { Button } from "@/components/ui";

/** Receipt page frame: print button, a way back, and 80 mm paper when printing. */
export function PrintFrame({ children, autoPrint = false }: { children: ReactNode; autoPrint?: boolean }) {
  useEffect(() => {
    if (autoPrint) window.print();
  }, [autoPrint]);
  return (
    <div className="space-y-4">
      <style>{"@media print { @page { size: 80mm auto; margin: 0; } body { background: white; } }"}</style>
      <div className="flex justify-center gap-2 print:hidden">
        <Button onClick={() => window.print()}>Print</Button>
        <Link href="/pos" className="rounded-md border border-border bg-surface px-3.5 py-2 text-sm font-medium hover:bg-background">
          Back to till
        </Link>
      </div>
      {children}
    </div>
  );
}
