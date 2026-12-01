"use client";

import { useQuery } from "@tanstack/react-query";
import { useParams } from "next/navigation";

import { SaleReceipt } from "@/components/pos/receipt";
import { ErrorNotice, Loading } from "@/components/ui";
import { api } from "@/lib/api";
import type { Sale } from "@/lib/pos";

import { PrintFrame } from "../../print";

export default function ReceiptPage() {
  const { id } = useParams<{ id: string }>();
  const sale = useQuery({ queryKey: ["sales", id], queryFn: () => api<Sale>(`/sales/${id}/`) });
  if (sale.isPending) return <Loading />;
  if (sale.error) return <ErrorNotice error={sale.error} />;
  return (
    <PrintFrame>
      <SaleReceipt sale={sale.data} />
    </PrintFrame>
  );
}
