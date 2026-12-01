"use client";

import { Badge, Card, Table, Td } from "@/components/ui";
import { formatDateTime } from "@/lib/permissions";
import { methodLabel, type SessionReport } from "@/lib/pos";

/** Cash reconciliation for one register session: expected cash from records vs the count. */
export function SessionReportView({ report }: { report: SessionReport }) {
  const { session: s, summary } = report;
  const difference = report.difference;
  const tone = difference === null ? "neutral" : difference === "0.00" ? "success" : "danger";
  return (
    <div className="space-y-4">
      <Card title={`Session ${s.number}`}>
        <dl className="grid gap-3 text-sm sm:grid-cols-4">
          <Fact label="Register">
            {s.register_code} · {s.register_name}
          </Fact>
          <Fact label="Cashier">{s.opened_by}</Fact>
          <Fact label="Opened">{formatDateTime(s.opened_at)}</Fact>
          <Fact label="Closed">{s.closed_at ? `${formatDateTime(s.closed_at)} by ${s.closed_by}` : "Still open"}</Fact>
          <Fact label="Sales">
            {summary.sales_count} · {summary.sales_total}
          </Fact>
          <Fact label="Discounts given">{summary.discount_total}</Fact>
          <Fact label="Returns">{summary.returns_count}</Fact>
          <Fact label="Status">
            <Badge tone={s.status === "open" ? "info" : "neutral"}>{s.status_label}</Badge>
          </Fact>
        </dl>
      </Card>
      <Card title="Takings by payment method">
        <Table head={["Method", "Taken", "Refunded", "Net"]}>
          {Object.entries(summary.by_method).map(([method, v]) => (
            <tr key={method}>
              <Td>{methodLabel(method)}</Td>
              <Td>{v.taken}</Td>
              <Td>{v.refunded}</Td>
              <Td className="font-medium">{v.net}</Td>
            </tr>
          ))}
        </Table>
        <p className="mt-3 text-xs text-muted">Match card and bank transfer totals against the terminal batch and the bank statement.</p>
      </Card>
      <Card title="Cash drawer">
        <dl className="grid max-w-md grid-cols-[1fr_auto] gap-x-6 gap-y-1 text-sm">
          <dt>Opening float</dt>
          <dd className="text-right">{summary.opening_float}</dd>
          <dt>Cash sales</dt>
          <dd className="text-right">+{summary.by_method.cash?.taken ?? "0.00"}</dd>
          <dt>Cash refunds</dt>
          <dd className="text-right">−{summary.by_method.cash?.refunded ?? "0.00"}</dd>
          <dt>Paid in</dt>
          <dd className="text-right">+{summary.paid_in}</dd>
          <dt>Paid out</dt>
          <dd className="text-right">−{summary.paid_out}</dd>
          <dt className="font-semibold">Expected cash</dt>
          <dd className="text-right font-semibold" data-testid="expected-cash">
            {summary.expected_cash}
          </dd>
          <dt>Counted cash</dt>
          <dd className="text-right" data-testid="counted-cash">
            {report.counted_cash ?? "—"}
          </dd>
          <dt>Difference</dt>
          <dd className="text-right" data-testid="cash-difference">
            {difference === null ? "—" : <Badge tone={tone}>{difference}</Badge>}
          </dd>
        </dl>
        {s.closing_note ? <p className="mt-3 text-sm">Note: {s.closing_note}</p> : null}
        {report.cash_movements.length ? (
          <div className="mt-4">
            <Table head={["Time", "Kind", "Amount", "Reason", "By", "Approved by"]}>
              {report.cash_movements.map((m) => (
                <tr key={m.id}>
                  <Td className="whitespace-nowrap text-xs">{formatDateTime(m.created_at)}</Td>
                  <Td>{m.kind_label}</Td>
                  <Td>{m.amount}</Td>
                  <Td>{m.reason}</Td>
                  <Td>{m.created_by}</Td>
                  <Td>{m.approved_by}</Td>
                </tr>
              ))}
            </Table>
          </div>
        ) : null}
      </Card>
    </div>
  );
}

function Fact({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <dt className="text-xs uppercase tracking-wide text-muted">{label}</dt>
      <dd className="mt-0.5">{children}</dd>
    </div>
  );
}
