import type { Metadata } from "next";
import { Suspense } from "react";

import { SandboxPay } from "@/components/store/sandbox-pay";
import { Loading } from "@/components/ui";

export const metadata: Metadata = { title: "Test payment", robots: { index: false, follow: false } };

export default function SandboxPayPage() {
  return (
    <Suspense fallback={<Loading />}>
      <SandboxPay />
    </Suspense>
  );
}
