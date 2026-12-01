"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";

import { StatusBadge } from "@/components/inventory/parts";
import { EmptyState, ErrorNotice, Loading, PageHeader } from "@/components/ui";
import { api } from "@/lib/api";
import { formatQuantity } from "@/lib/decimal";
import type { DeliveryRow } from "@/lib/delivery";

/** The signed-in driver's run: open deliveries and today's finished ones. */
export default function MyDeliveriesPage() {
  const mine = useQuery({
    queryKey: ["my-deliveries"],
    queryFn: () => api<DeliveryRow[]>("/deliveries/mine/"),
    refetchInterval: 60_000,
  });
  return (
    <>
      <PageHeader title="My deliveries" description="Open a delivery to dispatch it, confirm it with the recipient's signature or a photo, or record why it could not be delivered." />
      {mine.isPending ? (
        <Loading />
      ) : mine.error ? (
        <ErrorNotice error={mine.error} />
      ) : mine.data.length === 0 ? (
        <EmptyState>No deliveries assigned to you.</EmptyState>
      ) : (
        <ul className="space-y-3">
          {mine.data.map((d) => (
            <li key={d.id}>
              <Link href={`/erp/deliveries/${d.id}`} className="block rounded-lg border border-border bg-surface p-4 shadow-sm hover:border-blue">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-mono text-sm">{d.number}</span>
                  <StatusBadge status={d.status} label={d.status_label} />
                </div>
                <p className="mt-1 font-medium">
                  <bdi>{d.contact_name}</bdi> · <bdi>{d.area || "—"}</bdi>
                </p>
                <p className="text-sm text-muted">
                  {d.scheduled_date} · {d.slot_label} · {d.vehicle_plate ?? "—"} · {formatQuantity(d.weight_kg)} kg
                </p>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
