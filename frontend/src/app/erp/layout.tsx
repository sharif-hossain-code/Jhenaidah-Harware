import type { Metadata } from "next";
import { Suspense } from "react";

import { ErpShell } from "@/components/erp/shell";
import { Loading } from "@/components/ui";

export const metadata: Metadata = { title: { default: "ERP", template: "%s | Jhenaidah ERP" } };

export default function ErpLayout({ children }: LayoutProps<"/erp">) {
  return (
    <Suspense fallback={<Loading />}>
      <ErpShell>{children}</ErpShell>
    </Suspense>
  );
}
