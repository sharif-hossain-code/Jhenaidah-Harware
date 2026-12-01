"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState, type FormEvent } from "react";

import { Button, ErrorNotice, Field, Input } from "@/components/ui";
import { api } from "@/lib/api";

export function ResetPassword() {
  const params = useSearchParams();
  const uid = params.get("uid");
  const token = params.get("token");
  return uid && token ? <ConfirmForm uid={uid} token={token} /> : <RequestForm />;
}

function RequestForm() {
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api("/auth/password/reset/", { method: "POST", body: { email } });
      setSent(true);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  if (sent) {
    return (
      <p className="text-sm">
        If an active account uses that email, a reset link is on its way. The link works for 2 hours.{" "}
        <Link href="/login" className="text-blue hover:underline">
          Back to sign in
        </Link>
      </p>
    );
  }
  return (
    <form onSubmit={submit} className="space-y-4">
      <ErrorNotice error={error} />
      <Field label="Email" htmlFor="email">
        <Input id="email" type="email" required autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} />
      </Field>
      <Button type="submit" className="w-full" disabled={busy}>
        Send reset link
      </Button>
    </form>
  );
}

function ConfirmForm({ uid, token }: { uid: string; token: string }) {
  const [password, setPassword] = useState("");
  const [done, setDone] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api("/auth/password/reset/confirm/", {
        method: "POST",
        body: { uid, token, new_password: password },
      });
      setDone(true);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  if (done) {
    return (
      <p className="text-sm">
        Your password has been changed.{" "}
        <Link href="/login" className="text-blue hover:underline">
          Sign in
        </Link>
      </p>
    );
  }
  return (
    <form onSubmit={submit} className="space-y-4">
      <ErrorNotice error={error} />
      <Field label="New password" htmlFor="new-password" hint="At least 8 characters, not too common.">
        <Input
          id="new-password"
          type="password"
          required
          autoComplete="new-password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />
      </Field>
      <Button type="submit" className="w-full" disabled={busy}>
        Set new password
      </Button>
    </form>
  );
}
