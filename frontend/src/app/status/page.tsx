import type { Metadata } from "next";
import Link from "next/link";
import { connection } from "next/server";
import { Suspense } from "react";

import { ServiceStatus } from "@/components/status/service-status";
import { getServerApiBaseUrl } from "@/lib/config";
import { fetchReadiness } from "@/lib/health";

export const metadata: Metadata = { title: "System status" };

async function LiveStatus() {
  // Always check at request time; a cached health result would be misleading.
  await connection();
  const result = await fetchReadiness(getServerApiBaseUrl());
  return <ServiceStatus result={result} />;
}

export default function StatusPage() {
  return (
    <main className="mx-auto w-full max-w-2xl flex-1 px-4 py-10">
      <Link href="/" className="text-sm text-blue hover:underline">
        ← Home
      </Link>
      <h1 className="mt-4 text-2xl font-bold text-navy">System status</h1>
      <p className="mt-1 text-muted">Live check of the API, database and cache.</p>
      <div className="mt-6">
        <Suspense
          fallback={
            <p role="status" className="rounded-lg bg-surface p-6 text-muted shadow-sm">
              Checking services…
            </p>
          }
        >
          <LiveStatus />
        </Suspense>
      </div>
    </main>
  );
}
