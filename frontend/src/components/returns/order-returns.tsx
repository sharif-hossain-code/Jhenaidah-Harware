"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { StatusBadge } from "@/components/inventory/parts";
import {
  Button,
  Card,
  ErrorNotice,
  Field,
  Input,
  Select,
  Table,
  Td,
} from "@/components/ui";
import { api, type Paginated } from "@/lib/api";
import { formatPrice, formatQuantity, isDecimal } from "@/lib/decimal";
import {
  RETURN_REASONS,
  returnLines,
  type ReturnRequest,
  type Returnable,
} from "@/lib/returns";

/** An online order's returns, and the form to ask for one once goods are handed over. */
export function OrderReturns({
  orderId,
  canAsk,
}: {
  orderId: string;
  canAsk: boolean;
}) {
  const router = useRouter();
  const client = useQueryClient();
  const returns = useQuery({
    queryKey: ["return-requests", { order: orderId }],
    queryFn: () =>
      api<Paginated<ReturnRequest>>("/return-requests/", {
        params: { order: orderId },
      }),
  });
  const [asking, setAsking] = useState(false);
  const returnable = useQuery({
    queryKey: ["return-requests", "returnable", orderId],
    queryFn: () =>
      api<Returnable>("/return-requests/returnable/", {
        params: { order: orderId },
      }),
    enabled: asking,
  });
  const [quantities, setQuantities] = useState<Record<string, string>>({});
  const [reason, setReason] = useState("defective");
  const [note, setNote] = useState("");
  const lines = returnLines(quantities);
  const valid =
    lines.length > 0 &&
    Object.values(quantities).every((q) => !q.trim() || isDecimal(q));
  const create = useMutation({
    mutationFn: () =>
      api<ReturnRequest>("/return-requests/", {
        method: "POST",
        body: { order: orderId, reason, note: note.trim(), lines },
      }),
    onSuccess: (r) => {
      client.invalidateQueries({ queryKey: ["return-requests"] });
      router.push(`/erp/returns/${r.id}`);
    },
  });
  const list = returns.data?.results ?? [];
  if (!canAsk && list.length === 0) return null;
  return (
    <Card title="Returns">
      {list.length > 0 ? (
        <ul className="mb-3 space-y-2 text-sm">
          {list.map((r) => (
            <li key={r.id} className="flex flex-wrap items-center gap-2">
              <Link
                className="font-mono text-xs text-blue hover:underline"
                href={`/erp/returns/${r.id}`}
              >
                {r.number}
              </Link>
              <StatusBadge status={r.status} label={r.status_label} />
              <span className="text-xs text-muted">
                {r.reason_label} · {formatPrice(r.total)}
              </span>
            </li>
          ))}
        </ul>
      ) : null}
      {canAsk && !asking ? (
        <Button variant="secondary" onClick={() => setAsking(true)}>
          Start a return
        </Button>
      ) : null}
      {asking ? (
        <div className="space-y-3">
          {returnable.data ? (
            <p className="text-sm text-muted">
              Handed over {returnable.data.handed_over_on ?? "—"}; returns are
              accepted within {returnable.data.window_days} days.
            </p>
          ) : null}
          <ErrorNotice error={returnable.error} />
          {returnable.data ? (
            <Table head={["Item", "Can return", "Return"]}>
              {returnable.data.lines.map((l) => (
                <tr key={l.order_line}>
                  <Td>
                    {l.description}
                    <span className="block font-mono text-xs text-muted">
                      {l.sku}
                    </span>
                  </Td>
                  <Td>
                    {formatQuantity(l.returnable)} {l.unit_code}
                  </Td>
                  <Td>
                    <Input
                      aria-label={`Return quantity for ${l.sku}`}
                      inputMode="decimal"
                      className="max-w-24"
                      disabled={Number(l.returnable) <= 0}
                      value={quantities[l.order_line] ?? ""}
                      onChange={(e) =>
                        setQuantities((q) => ({
                          ...q,
                          [l.order_line]: e.target.value,
                        }))
                      }
                    />
                  </Td>
                </tr>
              ))}
            </Table>
          ) : null}
          <Field label="Reason" htmlFor="return-reason">
            <Select
              id="return-reason"
              value={reason}
              onChange={(e) => setReason(e.target.value)}
            >
              {RETURN_REASONS.map(([v, label]) => (
                <option key={v} value={v}>
                  {label}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Note" htmlFor="return-note">
            <Input
              id="return-note"
              value={note}
              maxLength={300}
              onChange={(e) => setNote(e.target.value)}
            />
          </Field>
          <div className="flex gap-2">
            <Button
              disabled={!valid || create.isPending}
              onClick={() => create.mutate()}
            >
              Ask for the return
            </Button>
            <Button variant="secondary" onClick={() => setAsking(false)}>
              Back
            </Button>
          </div>
          <ErrorNotice error={create.error} />
        </div>
      ) : null}
    </Card>
  );
}
