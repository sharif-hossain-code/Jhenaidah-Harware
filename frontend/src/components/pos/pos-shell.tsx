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
  if ((error && !unauthenticated) || (!isPending && !error && !me)) return <p className="p-6 text-danger">Could not load your account. Try reloading.</p>;
  const ready = !isPending && !unauthenticated && me;

  async function logout() {
    await api("/auth/logout/", { method: "POST" }).catch(() => undefined);
    setMe(null);
    router.replace("/login");
  }

  // The header renders straight away, so the till does not jump down once the
  // account has loaded.
  return (
    <div className="flex min-h-full flex-1 flex-col">
      <header className="flex min-h-16 flex-wrap items-center justify-between gap-3 bg-navy px-4 py-2 text-white print:hidden">
        <div className="min-w-0">
          <p className="text-base font-semibold leading-tight">Jhenaidah POS</p>
          <p className="truncate text-sm text-white/80">{ready ? me.organization?.name : " "}</p>
        </div>
        {ready ? (
          <div className="flex items-center gap-2 text-sm">
            <span className="me-1 text-white/80">
              Signed in as <span className="font-medium text-white">{me.username}</span>
            </span>
            <Link href="/erp" className="inline-flex h-11 items-center rounded-md px-4 font-medium text-white/90 hover:bg-white/10">
              ERP
            </Link>
            <Button variant="secondary" className="h-11 px-4" onClick={logout}>
              Sign out
            </Button>
          </div>
        ) : null}
      </header>
      <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-4 print:p-0">{ready ? children : <Loading />}</main>
    </div>
  );
}
