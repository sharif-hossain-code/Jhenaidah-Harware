"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, type ReactNode } from "react";

import { Button, Loading } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { canAnywhere, canOrganizationWide } from "@/lib/permissions";
import { useMe, useSetMe } from "@/lib/session";
import type { Me } from "@/lib/types";

type NavItem = { href: string; label: string; visible: (me: Me) => boolean };

const NAV: NavItem[] = [
  { href: "/erp", label: "Overview", visible: () => true },
  {
    href: "/erp/products",
    label: "Products",
    visible: (me) => canAnywhere(me, "products.view"),
  },
  {
    href: "/erp/catalog",
    label: "Catalogue setup",
    visible: (me) => canAnywhere(me, "products.view"),
  },
  {
    href: "/erp/price-lists",
    label: "Price lists",
    visible: (me) => canAnywhere(me, "pricing.view"),
  },
  {
    href: "/erp/price-check",
    label: "Price check",
    visible: (me) => canAnywhere(me, "products.view"),
  },
  {
    href: "/erp/customers",
    label: "Customers",
    visible: (me) => canAnywhere(me, "customers.view"),
  },
  {
    href: "/erp/suppliers",
    label: "Suppliers",
    visible: (me) => canAnywhere(me, "suppliers.view"),
  },
  {
    href: "/erp/stock",
    label: "Stock",
    visible: (me) => canAnywhere(me, "inventory.view"),
  },
  {
    href: "/erp/transfers",
    label: "Transfers",
    visible: (me) => canAnywhere(me, "inventory.view"),
  },
  {
    href: "/erp/adjustments",
    label: "Adjustments",
    visible: (me) => canAnywhere(me, "inventory.view"),
  },
  {
    href: "/erp/stocktakes",
    label: "Stocktakes",
    visible: (me) => canAnywhere(me, "inventory.view"),
  },
  {
    href: "/erp/purchase-requests",
    label: "Purchase requests",
    visible: (me) => canAnywhere(me, "purchasing.view"),
  },
  {
    href: "/erp/purchase-orders",
    label: "Purchase orders",
    visible: (me) => canAnywhere(me, "purchasing.view"),
  },
  {
    href: "/erp/supplier-invoices",
    label: "Supplier invoices",
    visible: (me) => canAnywhere(me, "purchasing.view"),
  },
  {
    href: "/erp/supplier-returns",
    label: "Supplier returns",
    visible: (me) => canAnywhere(me, "purchasing.view"),
  },
  {
    href: "/pos",
    label: "Point of sale",
    visible: (me) =>
      canAnywhere(me, "sales.create") && canAnywhere(me, "pos.open_register"),
  },
  {
    href: "/erp/sales",
    label: "Sales",
    visible: (me) => canAnywhere(me, "sales.view"),
  },
  {
    href: "/erp/quotations",
    label: "Quotations",
    visible: (me) => canAnywhere(me, "sales.view"),
  },
  {
    href: "/erp/sales-orders",
    label: "Sales orders",
    visible: (me) => canAnywhere(me, "sales.view"),
  },
  {
    href: "/erp/online-orders",
    label: "Online orders",
    visible: (me) => canAnywhere(me, "sales.view"),
  },
  {
    href: "/erp/store-settings",
    label: "Store settings",
    visible: (me) => canOrganizationWide(me, "ecommerce.manage"),
  },
  {
    href: "/erp/deliveries",
    label: "Deliveries",
    visible: (me) => canAnywhere(me, "deliveries.view"),
  },
  {
    href: "/erp/my-deliveries",
    label: "My deliveries",
    visible: (me) =>
      canAnywhere(me, "deliveries.deliver") &&
      !canAnywhere(me, "deliveries.view"),
  },
  {
    href: "/erp/delivery-setup",
    label: "Delivery setup",
    visible: (me) => canAnywhere(me, "deliveries.manage"),
  },
  {
    href: "/erp/sale-returns",
    label: "Customer returns",
    visible: (me) => canAnywhere(me, "sales.view"),
  },
  {
    href: "/erp/returns",
    label: "Online returns",
    visible: (me) =>
      ["sales.view", "inventory.receive", "inventory.approve"].some((c) =>
        canAnywhere(me, c),
      ),
  },
  {
    href: "/erp/warranty",
    label: "Warranty",
    visible: (me) => canAnywhere(me, "warranty.view"),
  },
  {
    href: "/erp/employees",
    label: "Employees",
    visible: (me) => canAnywhere(me, "employees.view"),
  },
  {
    href: "/erp/attendance",
    label: "Attendance",
    visible: (me) => canAnywhere(me, "attendance.view"),
  },
  {
    href: "/erp/leave",
    label: "Leave",
    visible: (me) => canAnywhere(me, "attendance.view"),
  },
  {
    href: "/erp/payroll",
    label: "Payroll records",
    visible: (me) => canOrganizationWide(me, "payroll.view"),
  },
  {
    href: "/erp/reports",
    label: "Reports",
    visible: (me) => canAnywhere(me, "reports.view"),
  },
  {
    href: "/erp/registers",
    label: "Registers",
    visible: (me) =>
      canAnywhere(me, "sales.view") || canAnywhere(me, "pos.manage"),
  },
  {
    href: "/erp/accounting",
    label: "Accounting",
    visible: (me) => canOrganizationWide(me, "accounting.view"),
  },
  {
    href: "/erp/branches",
    label: "Branches",
    visible: (me) => canAnywhere(me, "branches.view"),
  },
  {
    href: "/erp/warehouses",
    label: "Warehouses",
    visible: (me) => canAnywhere(me, "warehouses.view"),
  },
  {
    href: "/erp/users",
    label: "Users",
    visible: (me) => canOrganizationWide(me, "users.view"),
  },
  {
    href: "/erp/roles",
    label: "Roles",
    visible: (me) => canOrganizationWide(me, "roles.view"),
  },
  {
    href: "/erp/audit",
    label: "Audit log",
    visible: (me) => canOrganizationWide(me, "audit.view"),
  },
  { href: "/erp/account", label: "My account", visible: () => true },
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

  const items = NAV.filter((item) => item.visible(me));
  return (
    <div className="flex min-h-full flex-1 flex-col md:flex-row">
      <aside className="bg-navy text-white md:w-60 md:shrink-0">
        <div className="px-5 py-4">
          <p className="text-xs font-semibold uppercase tracking-wide text-gold">
            Jhenaidah ERP
          </p>
          <p className="mt-1 truncate text-sm text-white/80">
            {me.organization?.name ?? "No organization"}
          </p>
        </div>
        <nav
          aria-label="Main"
          className="flex gap-1 overflow-x-auto px-3 pb-3 md:flex-col md:overflow-visible"
        >
          {items.map((item) => {
            const active =
              item.href === "/erp"
                ? pathname === "/erp"
                : pathname.startsWith(item.href);
            return (
              <Link
                key={item.href}
                href={item.href}
                aria-current={active ? "page" : undefined}
                className={`whitespace-nowrap rounded-md px-3 py-2 text-sm ${
                  active
                    ? "bg-white/15 font-medium"
                    : "text-white/80 hover:bg-white/10"
                }`}
              >
                {item.label}
              </Link>
            );
          })}
        </nav>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex items-center justify-end gap-3 border-b border-border bg-surface px-6 py-3">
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
