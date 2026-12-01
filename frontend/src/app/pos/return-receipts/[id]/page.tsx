"use client";

import { useQuery } from "@tanstack/react-query";
import { useParams } from "next/navigation";

import { ReturnReceipt } from "@/components/pos/receipt";
import { ErrorNotice, Loading } from "@/components/ui";
import { api } from "@/lib/api";
import type { SaleReturn } from "@/lib/pos";

import { PrintFrame } from "../../print";

export default function ReturnReceiptPage() {
  const { id } = useParams<{ id: string }>();
  const ret = useQuery({ queryKey: ["sale-returns", id], queryFn: () => api<SaleReturn>(`/sale-returns/${id}/`) });
  if (ret.isPending) return <Loading />;
  if (ret.error) return <ErrorNotice error={ret.error} />;
  return (
    <PrintFrame>
      <ReturnReceipt ret={ret.data} />
    </PrintFrame>
  );
}
