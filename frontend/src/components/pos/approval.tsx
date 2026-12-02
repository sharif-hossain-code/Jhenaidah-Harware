"use client";

import { useMutation } from "@tanstack/react-query";
import { useState } from "react";

import { Button, ErrorNotice, Field, Input } from "@/components/ui";
import { api } from "@/lib/api";

import { Dialog } from "./dialog";

const WHAT: Record<string, string> = {
  "sales.discount": "this discount",
  "sales.cancel": "voiding this sale",
  "sales.refund": "this refund",
  "pos.cash_adjustment": "this cash movement",
  "customers.credit_override": "going over this customer's credit",
};

/**
 * A manager types their own username and password on the till. The backend checks
 * their permission in this branch and returns a one-time token for the next request.
 */
export function ManagerApproval({
  permission,
  branch,
  onApproved,
  onClose,
}: {
  permission: string;
  branch: string;
  onApproved: (token: string, approvedBy: string) => void;
  onClose: () => void;
}) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const approve = useMutation({
    mutationFn: () =>
      api<{ token: string; approved_by: string }>("/pos/approvals/", {
        method: "POST",
        body: { permission, branch, username: username.trim(), password },
      }),
    onSuccess: (r) => onApproved(r.token, r.approved_by),
    onError: () => setPassword(""),
  });
  return (
    <Dialog title="Manager approval" onClose={onClose}>
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          approve.mutate();
        }}
      >
        <p className="text-sm text-muted">A manager needs to approve {WHAT[permission] ?? "this"}. They sign in here; nothing changes on this till.</p>
        <Field label="Manager username" htmlFor="approve-user">
          <Input id="approve-user" autoComplete="off" value={username} onChange={(e) => setUsername(e.target.value)} />
        </Field>
        <Field label="Manager password" htmlFor="approve-pass">
          <Input id="approve-pass" type="password" autoComplete="off" value={password} onChange={(e) => setPassword(e.target.value)} />
        </Field>
        <ErrorNotice error={approve.error} />
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" disabled={!username.trim() || !password || approve.isPending}>
            Approve
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
