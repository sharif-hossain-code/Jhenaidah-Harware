"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { BackLink } from "@/components/inventory/parts";
import { Card, ErrorNotice, Field, Input, Loading, PageHeader, Table, Td } from "@/components/ui";
import { api } from "@/lib/api";
import { formatQuantity } from "@/lib/decimal";
import { qatarToday, type ReportRow } from "@/lib/delivery";

function monthAgo(): string {
  const d = new Date(`${qatarToday()}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() - 30);
  return d.toISOString().slice(0, 10);
}

function Rows({ rows, label }: { rows: ReportRow[]; label: string }) {
  if (rows.length === 0) return <p className="text-sm text-muted">No deliveries in this period.</p>;
  return (
    <Table head={[label, "Deliveries", "Delivered", "Still open", "Failed attempts", "First-attempt success", "Delivered weight"]}>
      {rows.map((r) => (
        <tr key={r.id ?? "none"}>
          <Td>{r.name}</Td>
          <Td>{r.total}</Td>
          <Td>{r.delivered}</Td>
          <Td>{r.open}</Td>
          <Td>{r.failed_attempts}</Td>
          <Td>{r.first_attempt_rate === null ? "—" : `${r.first_attempt_rate}%`}</Td>
          <Td>{formatQuantity(r.delivered_weight_kg)} kg</Td>
        </tr>
      ))}
    </Table>
  );
}

export default function DeliveryReportPage() {
  const [from, setFrom] = useState(monthAgo());
  const [to, setTo] = useState(qatarToday());
  const report = useQuery({
    queryKey: ["delivery-report", from, to],
    queryFn: () => api<{ by_driver: ReportRow[]; by_zone: ReportRow[] }>("/delivery-report/", { params: { from, to } }),
  });
  return (
    <>
      <BackLink href="/erp/deliveries">Deliveries</BackLink>
      <PageHeader title="Delivery report" description="Deliveries scheduled in the period, by driver and by zone. Cancelled deliveries are left out." />
      <div className="space-y-4">
        <Card>
          <div className="grid max-w-lg gap-3 sm:grid-cols-2">
            <Field label="From" htmlFor="rep-from">
              <Input id="rep-from" type="date" value={from} onChange={(e) => setFrom(e.target.value)} />
            </Field>
            <Field label="To" htmlFor="rep-to">
              <Input id="rep-to" type="date" value={to} onChange={(e) => setTo(e.target.value)} />
            </Field>
          </div>
        </Card>
        {report.isPending ? (
          <Loading />
        ) : report.error ? (
          <ErrorNotice error={report.error} />
        ) : (
          <>
            <Card title="By driver">
              <Rows rows={report.data.by_driver} label="Driver" />
            </Card>
            <Card title="By zone">
              <Rows rows={report.data.by_zone} label="Zone" />
            </Card>
          </>
        )}
      </div>
    </>
  );
}
