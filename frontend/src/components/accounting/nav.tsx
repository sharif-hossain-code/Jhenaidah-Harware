"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { formatAmount } from "@/lib/accounting";
import { canOrganizationWide } from "@/lib/permissions";
import { useMe } from "@/lib/session";

const TABS: { href: string; label: string; code: string }[] = [
  { href: "/erp/accounting", label: "Overview", code: "accounting.view" },
  { href: "/erp/accounting/journals", label: "Journals", code: "accounting.view" },
  { href: "/erp/accounting/events", label: "Automatic postings", code: "accounting.view" },
  { href: "/erp/accounting/payments", label: "Payments", code: "accounting.view" },
  { href: "/erp/accounting/expenses", label: "Expenses", code: "accounting.view" },
  { href: "/erp/accounting/bank", label: "Bank reconciliation", code: "accounting.view" },
  { href: "/erp/accounting/reports", label: "Reports", code: "accounting.view" },
  { href: "/erp/accounting/periods", label: "Periods", code: "accounting.view" },
  { href: "/erp/accounting/chart", label: "Chart of accounts", code: "accounting.view" },
];

/** Accounting sections. Every section is organization-wide. */
export function AccountingNav() {
  const pathname = usePathname();
  const { data: me } = useMe();
  return (
    <nav aria-label="Accounting" className="-mt-2 mb-6 flex gap-1 overflow-x-auto border-b border-border">
      {TABS.filter((t) => canOrganizationWide(me, t.code)).map((t) => {
        const active = t.href === "/erp/accounting" ? pathname === t.href : pathname.startsWith(t.href);
        return (
          <Link
            key={t.href}
            href={t.href}
            aria-current={active ? "page" : undefined}
            className={`whitespace-nowrap border-b-2 px-3 py-2 text-sm ${
              active ? "border-navy font-medium text-navy" : "border-transparent text-muted hover:text-foreground"
            }`}
          >
            {t.label}
          </Link>
        );
      })}
    </nav>
  );
}

/** An amount, right-aligned digits; negatives in brackets. */
export function Amount({ value, strong = false }: { value: string | null | undefined; strong?: boolean }) {
  return <span className={`tabular-nums ${strong ? "font-semibold" : ""}`}>{formatAmount(value)}</span>;
}
