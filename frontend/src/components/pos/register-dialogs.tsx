"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Button, Card, EmptyState, ErrorNotice, Field, Input, Loading, Select } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { isMoney } from "@/lib/money";
import { canInBranch } from "@/lib/permissions";
import { useRegisters, type CashMovement, type RegisterSession, type SessionReport } from "@/lib/pos";
import { useMe } from "@/lib/session";

import { ManagerApproval } from "./approval";
import { Dialog } from "./dialog";

/** Shown when the cashier has no open session: pick a till and count the float. */
export function OpenRegister() {
  const client = useQueryClient();
  const registers = useRegisters();
  const [register, setRegister] = useState("");
  const [float, setFloat] = useState("");
  const open = useMutation({
    mutationFn: () => api<RegisterSession>("/register-sessions/open/", { method: "POST", body: { register, opening_float: float.trim() } }),
    onSuccess: (s) => client.setQueryData(["register-sessions", "current"], s),
  });
  if (registers.isPending) return <Loading />;
  const free = (registers.data ?? []).filter((r) => !r.open_session);
  return (
    <div className="mx-auto max-w-md">
      <Card title="Open a register">
        {!registers.data?.length ? (
          <EmptyState>No registers are set up for your branch. Ask a manager to add one under Registers in the ERP.</EmptyState>
        ) : (
          <form
            className="space-y-4"
            onSubmit={(e) => {
              e.preventDefault();
              open.mutate();
            }}
          >
            <Field label="Register" htmlFor="open-register">
              <Select id="open-register" value={register} onChange={(e) => setRegister(e.target.value)}>
                <option value="">Choose…</option>
                {free.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.code} · {r.name} ({r.branch_code})
                  </option>
                ))}
              </Select>
            </Field>
            {registers.data.some((r) => r.open_session) ? (
              <p className="text-xs text-muted">
                In use: {registers.data.filter((r) => r.open_session).map((r) => `${r.code} (${r.open_session?.opened_by})`).join(", ")}
              </p>
            ) : null}
            <Field label="Opening float (cash in the drawer)" htmlFor="open-float" error={float.trim() && !isMoney(float) ? "Enter an amount." : undefined}>
              <Input id="open-float" inputMode="decimal" className="h-11 text-lg" value={float} onChange={(e) => setFloat(e.target.value)} />
            </Field>
            <ErrorNotice error={open.error} />
            <Button type="submit" className="h-12 w-full" disabled={!register || !isMoney(float) || open.isPending}>
              Open register
            </Button>
          </form>
        )}
      </Card>
    </div>
  );
}

export function CashDialog({ session, onClose }: { session: RegisterSession; onClose: () => void }) {
  const { data: me } = useMe();
  const [kind, setKind] = useState<"paid_in" | "paid_out">("paid_out");
  const [amount, setAmount] = useState("");
  const [reason, setReason] = useState("");
  const [asking, setAsking] = useState(false);
  const [saved, setSaved] = useState<CashMovement | null>(null);
  const save = useMutation({
    mutationFn: (approval: string | null) =>
      api<CashMovement>(`/register-sessions/${session.id}/cash/`, {
        method: "POST",
        body: { kind, amount: amount.trim(), reason: reason.trim(), ...(approval ? { approval } : {}) },
      }),
    onSuccess: setSaved,
    onError: (e) => {
      if (e instanceof ApiError && e.body.code === "approval_required") setAsking(true);
    },
  });
  const allowed = canInBranch(me, "pos.cash_adjustment", session.branch);
  return (
    <Dialog title="Cash in or out" onClose={onClose}>
      {saved ? (
        <div className="space-y-4" role="status">
          <p>
            {saved.kind_label} {saved.amount} recorded (approved by {saved.approved_by}).
          </p>
          <Button onClick={onClose}>Done</Button>
        </div>
      ) : (
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault();
            if (allowed) save.mutate(null);
            else setAsking(true);
          }}
        >
          <Field label="Kind" htmlFor="cash-kind">
            <Select id="cash-kind" value={kind} onChange={(e) => setKind(e.target.value as "paid_in" | "paid_out")}>
              <option value="paid_out">Paid out (cash taken from the drawer)</option>
              <option value="paid_in">Paid in (cash added to the drawer)</option>
            </Select>
          </Field>
          <Field label="Amount" htmlFor="cash-amount">
            <Input id="cash-amount" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} />
          </Field>
          <Field label="Reason" htmlFor="cash-reason">
            <Input id="cash-reason" value={reason} onChange={(e) => setReason(e.target.value)} />
          </Field>
          <ErrorNotice error={save.error} />
          <div className="flex justify-end gap-2">
            <Button type="button" variant="secondary" onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit" disabled={!isMoney(amount) || !reason.trim() || save.isPending}>
              Record
            </Button>
          </div>
        </form>
      )}
      {asking ? (
        <ManagerApproval
          permission="pos.cash_adjustment"
          branch={session.branch}
          onClose={() => setAsking(false)}
          onApproved={(t) => {
            setAsking(false);
            save.mutate(t);
          }}
        />
      ) : null}
    </Dialog>
  );
}

export function CloseDialog({ session, onClose }: { session: RegisterSession; onClose: () => void }) {
  const router = useRouter();
  const client = useQueryClient();
  const [counted, setCounted] = useState("");
  const [note, setNote] = useState("");
  const close = useMutation({
    mutationFn: () => api<SessionReport>(`/register-sessions/${session.id}/close/`, { method: "POST", body: { counted_cash: counted.trim(), note } }),
    onSuccess: (report) => {
      client.setQueryData(["register-sessions", report.session.id, "report"], report);
      client.setQueryData(["register-sessions", "current"], null);
      router.push(`/pos/sessions/${report.session.id}`);
    },
  });
  return (
    <Dialog title="Close register" onClose={onClose}>
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          close.mutate();
        }}
      >
        <p className="text-sm text-muted">Count the cash in the drawer, including the opening float. The expected amount is shown after closing, so the count is not influenced by it.</p>
        <Field label="Counted cash" htmlFor="close-counted">
          <Input id="close-counted" inputMode="decimal" className="h-11 text-lg" value={counted} onChange={(e) => setCounted(e.target.value)} />
        </Field>
        <Field label="Note (optional)" htmlFor="close-note">
          <Input id="close-note" value={note} onChange={(e) => setNote(e.target.value)} />
        </Field>
        <ErrorNotice error={close.error} />
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" variant="danger" disabled={!isMoney(counted) || close.isPending}>
            Close register
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
