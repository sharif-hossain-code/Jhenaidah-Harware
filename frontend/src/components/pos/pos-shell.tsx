"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, type ReactNode } from "react";

import { Button, Loading } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { useMe, useSetMe } from "@/lib/session";

/** Full-screen frame for the till: no ERP sidebar, large touch targets. */
export function PosShell({ children }: { children: ReactNode }) {
  const router = useRouter();
  const { data: me, error, isPending } = useMe();
  const setMe = useSetMe();
  const unauthenticated = error instanceof ApiError && (error.status === 401 || error.status === 403);
  useEffect(() => {
    if (unauthenticated) router.replace("/login");
  }, [unauthenticated, router]);
  if (isPending || unauthenticated) return <Loading />;
  if (error || !me) return <p className="p-6 text-danger">Could not load your account. Try reloading.</p>;

  async function logout() {
    await api("/auth/logout/", { method: "POST" }).catch(() => undefined);
    setMe(null);
    router.replace("/login");
  }

  return (
    <div className="flex min-h-full flex-1 flex-col">
      <header className="flex flex-wrap items-center justify-between gap-3 bg-navy px-4 py-3 text-white print:hidden">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-gold">Jhenaidah POS</p>
          <p className="text-sm text-white/80">{me.organization?.name}</p>
        </div>
        <div className="flex items-center gap-3 text-sm">
          <span className="text-white/80">
            Signed in as <span className="font-medium text-white">{me.username}</span>
          </span>
          <Link href="/erp" className="rounded-md px-3 py-2 text-white/80 hover:bg-white/10">
            ERP
          </Link>
          <Button variant="secondary" onClick={logout}>
            Sign out
          </Button>
        </div>
      </header>
      <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-4 print:p-0">{children}</main>
    </div>
  );
}
