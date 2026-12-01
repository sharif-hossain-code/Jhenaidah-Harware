"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { Button, EmptyState, ErrorNotice, Field, Input, Loading } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { formatDateTime } from "@/lib/permissions";
import type { RegisterSession, Sale } from "@/lib/pos";

import { ManagerApproval } from "./approval";
import { Dialog } from "./dialog";

/** Parked carts in this branch: resume one into the cart, or void it. */
export function ResumeDialog({ session, onResume, onClose }: { session: RegisterSession; onResume: (sale: Sale) => void; onClose: () => void }) {
  const client = useQueryClient();
  const list = useQuery({
    queryKey: ["suspended-sales", session.branch],
    queryFn: () => api<Sale[]>("/sales/suspended/", { params: { branch: session.branch } }),
  });
  const [voiding, setVoiding] = useState<Sale | null>(null);
  const [reason, setReason] = useState("");
  const [asking, setAsking] = useState(false);
  const [loading, setLoading] = useState<string | null>(null);
  const voidSale = useMutation({
    mutationFn: (approval: string | null) =>
      api<Sale>(`/sales/${voiding?.id}/void/`, { method: "POST", body: { reason: reason.trim(), ...(approval ? { approval } : {}) } }),
    onSuccess: () => {
      setVoiding(null);
      setReason("");
      client.invalidateQueries({ queryKey: ["suspended-sales"] });
    },
    onError: (e) => {
      if (e instanceof ApiError && e.body.code === "approval_required") setAsking(true);
    },
  });

  return (
    <Dialog title="Suspended sales" onClose={onClose} wide>
      {list.isPending ? (
        <Loading />
      ) : list.error ? (
        <ErrorNotice error={list.error} />
      ) : list.data.length === 0 ? (
        <EmptyState>No suspended sales in this branch.</EmptyState>
      ) : (
        <ul className="divide-y divide-border" aria-label="Suspended sales">
          {list.data.map((s) => (
            <li key={s.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
              <div>
                <p className="font-medium">{s.customer_name || "Walk-in"}</p>
                <p className="text-xs text-muted">
                  {formatDateTime(s.created_at)} · {s.created_by} · {s.lines.length} item(s) · {s.total}
                </p>
              </div>
              <div className="flex gap-2">
                <Button
                  disabled={loading !== null}
                  onClick={async () => {
                    setLoading(s.id);
                    try {
                      await onResume(s);
                    } finally {
                      setLoading(null);
                    }
                  }}
                >
                  Resume
                </Button>
                <Button variant="secondary" onClick={() => setVoiding(s)}>
                  Void
                </Button>
              </div>
            </li>
          ))}
        </ul>
      )}
      {voiding ? (
        <form
          className="mt-4 space-y-3 rounded-md border border-dashed border-border p-3"
          onSubmit={(e) => {
            e.preventDefault();
            voidSale.mutate(null);
          }}
        >
          <p className="text-sm">
            Void the suspended sale for <span className="font-medium">{voiding.customer_name || "walk-in"}</span>?
          </p>
          <Field label="Reason for voiding" htmlFor="void-reason">
            <Input id="void-reason" value={reason} onChange={(e) => setReason(e.target.value)} />
          </Field>
          <ErrorNotice error={voidSale.error instanceof ApiError && voidSale.error.body.code === "approval_required" ? null : voidSale.error} />
          <Button type="submit" variant="danger" disabled={!reason.trim() || voidSale.isPending}>
            Void sale
          </Button>
        </form>
      ) : null}
      {asking ? (
        <ManagerApproval
          permission="sales.cancel"
          branch={session.branch}
          onClose={() => setAsking(false)}
          onApproved={(t) => {
            setAsking(false);
            voidSale.mutate(t);
          }}
        />
      ) : null}
    </Dialog>
  );
}
