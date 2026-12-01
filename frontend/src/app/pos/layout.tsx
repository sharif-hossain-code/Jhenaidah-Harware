import type { Metadata } from "next";
import { Suspense } from "react";

import { PosShell } from "@/components/pos/pos-shell";
import { Loading } from "@/components/ui";

export const metadata: Metadata = { title: { default: "POS", template: "%s | Jhenaidah POS" } };

export default function PosLayout({ children }: LayoutProps<"/pos">) {
  return (
    <Suspense fallback={<Loading />}>
      <PosShell>{children}</PosShell>
    </Suspense>
  );
}
