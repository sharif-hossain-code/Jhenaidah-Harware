"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useParams } from "next/navigation";
import { useState } from "react";

import { BackLink, Facts, StatusBadge } from "@/components/inventory/parts";
import {
  Button,
  Card,
  ErrorNotice,
  Field,
  Input,
  Loading,
  PageHeader,
  Select,
} from "@/components/ui";
import { api } from "@/lib/api";
import { formatQuantity } from "@/lib/decimal";
import { useWarehouses } from "@/lib/inventory";
import { canInBranch, formatDateTime } from "@/lib/permissions";
import { useMe } from "@/lib/session";
import {
  claimActions,
  type ClaimAction,
  type WarrantyClaim,
} from "@/lib/warranty";

const LABELS: Record<ClaimAction, string> = {
  inspect: "Record inspection",
  repair: "Approve repair",
  replace: "Approve replacement",
  reject: "Reject claim",
  complete: "Complete",
};

export default function ClaimPage() {
  const { id } = useParams<{ id: string }>();
  const { data: me } = useMe();
  const warehouses = useWarehouses();
  const client = useQueryClient();
  const [asking, setAsking] = useState<ClaimAction | "note" | null>(null);
  const [text, setText] = useState("");
  const [warehouse, setWarehouse] = useState("");
  const [serial, setSerial] = useState("");
  const claim = useQuery({
    queryKey: ["warranty-claims", id],
    queryFn: () => api<WarrantyClaim>(`/warranty-claims/${id}/`),
  });
  const step = useMutation({
    mutationFn: ({ name }: { name: ClaimAction | "note" }) => {
      const path = ["repair", "replace", "reject"].includes(name)
        ? "decide"
        : name;
      const body =
        path === "decide"
          ? { decision: name, reason: text.trim() }
          : name === "complete"
            ? {
                note: text.trim(),
                ...(warehouse ? { warehouse } : {}),
                serial: serial.trim(),
              }
            : { note: text.trim() };
      return api<WarrantyClaim>(`/warranty-claims/${id}/${path}/`, {
        method: "POST",
        body,
      });
    },
    onSuccess: (c) => {
      client.setQueryData(["warranty-claims", id], c);
      client.invalidateQueries({ queryKey: ["warranty-claims"] });
      setAsking(null);
      setText("");
    },
  });
  if (claim.isPending) return <Loading />;
  if (claim.error) return <ErrorNotice error={claim.error} />;
  const c = claim.data;
  const can = {
    claim: canInBranch(me, "warranty.claim", c.branch),
    approve: canInBranch(me, "warranty.approve", c.branch),
  };
  const actions = claimActions(c, can);
  const needsText =
    asking === "inspect" || asking === "reject" || asking === "note";
  const replacing = asking === "complete" && c.status === "replace";
  const ready =
    asking && (!needsText || text.trim()) && (!replacing || warehouse);

  return (
    <>
      <BackLink href="/erp/warranty">Warranty claims</BackLink>
      <PageHeader
        title={`Warranty claim ${c.number}`}
        description={`${c.customer_name} · ${c.description} (${c.sku}${c.serial_number ? `, serial ${c.serial_number}` : ""}) · ${c.branch_code}`}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <span data-testid="claim-status">
              <StatusBadge status={c.status} label={c.status_label} main />
            </span>
            {actions.map((name) => (
              <Button
                key={name}
                variant={name === "reject" ? "secondary" : "primary"}
                disabled={step.isPending}
                onClick={() => setAsking(name)}
              >
                {LABELS[name]}
              </Button>
            ))}
            {can.claim ? (
              <Button variant="ghost" onClick={() => setAsking("note")}>
                Add note
              </Button>
            ) : null}
          </div>
        }
      />
      <ErrorNotice error={step.error} />
      {asking ? (
        <div className="mb-4">
          <Card>
            <form
              className="flex flex-wrap items-end gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                if (ready) step.mutate({ name: asking });
              }}
            >
              {replacing ? (
                <>
                  <Field label="Replacement from" htmlFor="claim-warehouse">
                    <Select
                      id="claim-warehouse"
                      value={warehouse}
                      onChange={(e) => setWarehouse(e.target.value)}
                    >
                      <option value="">Choose a warehouse</option>
                      {(warehouses.data ?? []).map((w) => (
                        <option key={w.id} value={w.id}>
                          {w.code} · {w.name}
                        </option>
                      ))}
                    </Select>
                  </Field>
                  {c.serial_number ? (
                    <Field
                      label="Replacement serial number"
                      htmlFor="claim-new-serial"
                    >
                      <Input
                        id="claim-new-serial"
                        className="font-mono"
                        value={serial}
                        onChange={(e) => setSerial(e.target.value)}
                      />
                    </Field>
                  ) : null}
                </>
              ) : null}
              <div className="min-w-64 flex-1">
                <Field
                  label={
                    asking === "inspect"
                      ? "What did the inspection find?"
                      : asking === "reject"
                        ? "Why is it rejected?"
                        : asking === "note"
                          ? "Note"
                          : "Note (optional)"
                  }
                  htmlFor="claim-text"
                >
                  <Input
                    id="claim-text"
                    value={text}
                    onChange={(e) => setText(e.target.value)}
                    autoFocus
                  />
                </Field>
              </div>
              <Button type="submit" disabled={!ready || step.isPending}>
                {asking === "note" ? "Save note" : LABELS[asking]}
              </Button>
              <Button
                type="button"
                variant="secondary"
                onClick={() => setAsking(null)}
              >
                Back
              </Button>
            </form>
          </Card>
        </div>
      ) : null}
      <Facts
        items={[
          [
            "Sale",
            `${c.source_type_label} ${c.source_number}, ${c.purchased_on}`,
          ],
          ["Quantity", formatQuantity(c.quantity)],
          [
            "Policy",
            `${c.policy_snapshot.name ?? c.policy_snapshot.code ?? "—"}: covered until ${c.warranty_ends_on}`,
          ],
          [
            "Customer",
            `${c.customer_name}${c.customer_phone ? ` · ${c.customer_phone}` : ""}`,
          ],
          ["Problem", c.problem],
          ["Inspection", c.inspection_note || null],
          [
            "Decision",
            c.decided_at
              ? `${c.decided_by_name ?? "—"}, ${formatDateTime(c.decided_at)}${c.decision_reason ? ` (${c.decision_reason})` : ""}`
              : null,
          ],
          [
            "Replacement",
            c.replacement_warehouse_code
              ? `From ${c.replacement_warehouse_code}${c.replacement_serial ? `, serial ${c.replacement_serial}` : ""}`
              : null,
          ],
        ]}
      />
      {c.policy_snapshot.terms ? (
        <Card title="Policy terms (as sold)">
          <p className="whitespace-pre-line text-sm">
            {c.policy_snapshot.terms}
          </p>
        </Card>
      ) : null}
      <div className="mt-6">
        <Card title="Service history">
          <ol className="space-y-2 text-sm" aria-label="Service history">
            {c.history.map((h) => (
              <li key={h.id} className="flex flex-wrap gap-2">
                <span className="whitespace-nowrap text-xs text-muted">
                  {formatDateTime(h.created_at)}
                </span>
                <span className="font-medium">{h.status_label}</span>
                <span className="text-muted">{h.recorded_by_name}</span>
                {h.note ? <span>· {h.note}</span> : null}
              </li>
            ))}
          </ol>
        </Card>
      </div>
    </>
  );
}
