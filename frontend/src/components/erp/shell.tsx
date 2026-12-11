"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";

import { Button, Loading } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { canAnywhere, canOrganizationWide } from "@/lib/permissions";
import { useMe, useSetMe } from "@/lib/session";
import type { Me } from "@/lib/types";

type NavItem = { href: string; label: string; visible: (me: Me) => boolean };
type NavGroup = { title: string | null; items: NavItem[] };

/** The sidebar, grouped the way the yard works: sell, ship, stock, buy, people, money, admin. */
const NAV: NavGroup[] = [
  {
    title: null,
    items: [
      { href: "/erp", label: "Overview", visible: () => true },
    ],
  },
  {
    title: "Catalogue",
    items: [
      { href: "/erp/products", label: "Products", visible: (me) => canAnywhere(me, "products.view") },
      { href: "/erp/catalog", label: "Catalogue setup", visible: (me) => canAnywhere(me, "products.view") },
      { href: "/erp/price-lists", label: "Price lists", visible: (me) => canAnywhere(me, "pricing.view") },
      { href: "/erp/price-check", label: "Price check", visible: (me) => canAnywhere(me, "products.view") },
    ],
  },
  {
    title: "Selling",
    items: [
      { href: "/pos", label: "Point of sale", visible: (me) =>
      canAnywhere(me, "sales.create") && canAnywhere(me, "pos.open_register") },
      { href: "/erp/sales", label: "Sales", visible: (me) => canAnywhere(me, "sales.view") },
      { href: "/erp/quotations", label: "Quotations", visible: (me) => canAnywhere(me, "sales.view") },
      { href: "/erp/sales-orders", label: "Sales orders", visible: (me) => canAnywhere(me, "sales.view") },
      { href: "/erp/customers", label: "Customers", visible: (me) => canAnywhere(me, "customers.view") },
      { href: "/erp/sale-returns", label: "Customer returns", visible: (me) => canAnywhere(me, "sales.view") },
      { href: "/erp/registers", label: "Registers", visible: (me) =>
      canAnywhere(me, "sales.view") || canAnywhere(me, "pos.manage") },
      { href: "/erp/warranty", label: "Warranty", visible: (me) => canAnywhere(me, "warranty.view") },
    ],
  },
  {
    title: "Online store",
    items: [
      { href: "/erp/online-orders", label: "Online orders", visible: (me) => canAnywhere(me, "sales.view") },
      { href: "/erp/returns", label: "Online returns", visible: (me) =>
      ["sales.view", "inventory.receive", "inventory.approve"].some((c) =>
        canAnywhere(me, c),
      ) },
      { href: "/erp/store-settings", label: "Store settings", visible: (me) => canOrganizationWide(me, "ecommerce.manage") },
    ],
  },
  {
    title: "Delivery",
    items: [
      { href: "/erp/deliveries", label: "Deliveries", visible: (me) => canAnywhere(me, "deliveries.view") },
      { href: "/erp/my-deliveries", label: "My deliveries", visible: (me) =>
      canAnywhere(me, "deliveries.deliver") &&
      !canAnywhere(me, "deliveries.view") },
      { href: "/erp/delivery-setup", label: "Delivery setup", visible: (me) => canAnywhere(me, "deliveries.manage") },
    ],
  },
  {
    title: "Stock",
    items: [
      { href: "/erp/stock", label: "Stock", visible: (me) => canAnywhere(me, "inventory.view") },
      { href: "/erp/transfers", label: "Transfers", visible: (me) => canAnywhere(me, "inventory.view") },
      { href: "/erp/adjustments", label: "Adjustments", visible: (me) => canAnywhere(me, "inventory.view") },
      { href: "/erp/stocktakes", label: "Stocktakes", visible: (me) => canAnywhere(me, "inventory.view") },
      { href: "/erp/warehouses", label: "Warehouses", visible: (me) => canAnywhere(me, "warehouses.view") },
    ],
  },
  {
    title: "Purchasing",
    items: [
      { href: "/erp/suppliers", label: "Suppliers", visible: (me) => canAnywhere(me, "suppliers.view") },
      { href: "/erp/purchase-requests", label: "Purchase requests", visible: (me) => canAnywhere(me, "purchasing.view") },
      { href: "/erp/purchase-orders", label: "Purchase orders", visible: (me) => canAnywhere(me, "purchasing.view") },
      { href: "/erp/supplier-invoices", label: "Supplier invoices", visible: (me) => canAnywhere(me, "purchasing.view") },
      { href: "/erp/supplier-returns", label: "Supplier returns", visible: (me) => canAnywhere(me, "purchasing.view") },
    ],
  },
  {
    title: "People",
    items: [
      { href: "/erp/employees", label: "Employees", visible: (me) => canAnywhere(me, "employees.view") },
      { href: "/erp/attendance", label: "Attendance", visible: (me) => canAnywhere(me, "attendance.view") },
      { href: "/erp/leave", label: "Leave", visible: (me) => canAnywhere(me, "attendance.view") },
      { href: "/erp/payroll", label: "Payroll records", visible: (me) => canOrganizationWide(me, "payroll.view") },
    ],
  },
  {
    title: "Finance",
    items: [
      { href: "/erp/accounting", label: "Accounting", visible: (me) => canOrganizationWide(me, "accounting.view") },
      { href: "/erp/reports", label: "Reports", visible: (me) => canAnywhere(me, "reports.view") },
    ],
  },
  {
    title: "Administration",
    items: [
      { href: "/erp/branches", label: "Branches", visible: (me) => canAnywhere(me, "branches.view") },
      { href: "/erp/users", label: "Users", visible: (me) => canOrganizationWide(me, "users.view") },
      { href: "/erp/roles", label: "Roles", visible: (me) => canOrganizationWide(me, "roles.view") },
      { href: "/erp/audit", label: "Audit log", visible: (me) => canOrganizationWide(me, "audit.view") },
    ],
  },
  {
    title: null,
    items: [
      { href: "/erp/account", label: "My account", visible: () => true },
    ],
  },
];

export function ErpShell({ children }: { children: ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const { data: me, error, isPending } = useMe();
  const setMe = useSetMe();
  const unauthenticated =
    error instanceof ApiError && (error.status === 401 || error.status === 403);

  useEffect(() => {
    if (unauthenticated) router.replace("/login");
  }, [unauthenticated, router]);

  if (isPending || unauthenticated) return <Loading />;
  if (error || !me)
    return (
      <p className="p-6 text-danger">
        Could not load your account. Try reloading.
      </p>
    );

  async function logout() {
    await api("/auth/logout/", { method: "POST" }).catch(() => undefined);
    setMe(null);
    router.replace("/login");
  }

  const groups = NAV.map((g) => ({ ...g, items: g.items.filter((item) => item.visible(me)) })).filter((g) => g.items.length);
  return (
    <div className="flex min-h-full flex-1 flex-col md:flex-row">
      <aside className="bg-navy text-white md:sticky md:top-0 md:flex md:h-dvh md:w-64 md:shrink-0 md:flex-col">
        <div className="border-b-4 border-gold px-5 py-4">
          <p className="text-base font-extrabold tracking-tight">Jhenaidah ERP</p>
          <p className="mt-0.5 truncate text-sm text-white/75">{me.organization?.name ?? "No organization"}</p>
        </div>
        <SideNav groups={groups} pathname={pathname} />
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex items-center justify-end gap-3 border-b border-border bg-surface px-4 py-3 md:px-8">
          <span className="text-sm text-muted">
            Signed in as{" "}
            <span className="font-medium text-foreground">{me.username}</span>
          </span>
          <Button variant="secondary" onClick={logout}>
            Sign out
          </Button>
        </header>
        <main className="flex-1 px-4 py-6 md:px-8">{children}</main>
      </div>
    </div>
  );
}

function isActive(href: string, pathname: string): boolean {
  return href === "/erp" ? pathname === "/erp" : pathname === href || pathname.startsWith(`${href}/`);
}

/**
 * Grouped navigation with a "Go to" filter: type part of a page name, Enter opens the
 * first match. On a phone the whole menu folds behind one button.
 */
function SideNav({ groups, pathname }: { groups: NavGroup[]; pathname: string }) {
  const router = useRouter();
  const [filter, setFilter] = useState("");
  const [open, setOpen] = useState(false);
  const q = filter.trim().toLowerCase();
  const shown = q
    ? groups
        .map((g) => ({ ...g, items: g.items.filter((i) => i.label.toLowerCase().includes(q) || g.title?.toLowerCase().includes(q)) }))
        .filter((g) => g.items.length)
    : groups;
  const first = shown[0]?.items[0];
  const current = groups.flatMap((g) => g.items).find((i) => isActive(i.href, pathname));

  // Close the phone menu after moving to another page.
  const [lastPath, setLastPath] = useState(pathname);
  if (lastPath !== pathname) {
    setLastPath(pathname);
    setOpen(false);
    setFilter("");
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <button
        type="button"
        aria-expanded={open}
        aria-controls="erp-nav"
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center justify-between px-5 py-3 text-sm font-semibold md:hidden"
      >
        <span>{current?.label ?? "Menu"}</span>
        <svg aria-hidden viewBox="0 0 20 20" className={`size-4 transition-transform duration-200 ${open ? "rotate-180" : ""}`}>
          <path d="M5 7.5 10 12.5 15 7.5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </button>
      <div id="erp-nav" className={`${open ? "flex" : "hidden"} min-h-0 flex-1 flex-col md:flex`}>
        <div className="px-3 pt-3">
          <label htmlFor="erp-nav-filter" className="sr-only">
            Go to a page
          </label>
          <input
            id="erp-nav-filter"
            type="search"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && first) {
                e.preventDefault();
                router.push(first.href);
              } else if (e.key === "Escape") {
                setFilter("");
              }
            }}
            placeholder="Go to…"
            autoComplete="off"
            className="w-full rounded-md border border-white/15 bg-white/10 px-3 py-2 text-sm text-white placeholder:text-white/60 focus-visible:border-gold focus-visible:outline-none"
          />
        </div>
        <nav aria-label="Main" className="min-h-0 flex-1 overflow-y-auto px-3 pb-6 pt-2">
          {shown.length === 0 ? <p className="px-3 py-2 text-sm text-white/70">No page matches.</p> : null}
          {shown.map((g, gi) => (
            <div key={g.title ?? `g${gi}`} className={g.title ? "mt-4" : "mt-1"}>
              {g.title ? <p className="px-3 pb-1 text-xs font-semibold text-gold">{g.title}</p> : null}
              <ul className="space-y-0.5">
                {g.items.map((item) => {
                  const active = isActive(item.href, pathname);
                  const target = q && item === first;
                  return (
                    <li key={item.href}>
                      <Link
                        href={item.href}
                        aria-current={active ? "page" : undefined}
                        className={`relative block rounded-md px-3 py-1.5 text-sm transition-colors ${
                          active
                            ? "bg-white/15 font-semibold text-white before:absolute before:inset-y-1.5 before:start-0 before:w-1 before:rounded-full before:bg-gold"
                            : target
                              ? "bg-white/10 text-white"
                              : "text-white/80 hover:bg-white/10 hover:text-white"
                        }`}
                      >
                        {item.label}
                      </Link>
                    </li>
                  );
                })}
              </ul>
            </div>
          ))}
        </nav>
      </div>
    </div>
  );
}
