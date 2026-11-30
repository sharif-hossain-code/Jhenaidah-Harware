"use client";

import { useMutation } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import { Button, Card, ErrorNotice, Field, Input, PageHeader } from "@/components/ui";
import { api } from "@/lib/api";
import { useMe } from "@/lib/session";

export default function AccountPage() {
  const { data: me } = useMe();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const change = useMutation({
    mutationFn: () =>
      api("/auth/password/change/", { method: "POST", body: { current_password: current, new_password: next } }),
    onSuccess: () => {
      setCurrent("");
      setNext("");
    },
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    change.mutate();
  }

  return (
    <>
      <PageHeader title="My account" description={me ? `${me.username} · ${me.email || "no email set"}` : undefined} />
      <div className="max-w-md">
        <Card title="Change password">
          <form onSubmit={submit} className="space-y-4">
            <ErrorNotice error={change.error} />
            {change.isSuccess ? <p className="text-sm text-success">Password changed.</p> : null}
            <Field label="Current password" htmlFor="current-password">
              <Input
                id="current-password"
                type="password"
                required
                autoComplete="current-password"
                value={current}
                onChange={(e) => setCurrent(e.target.value)}
              />
            </Field>
            <Field label="New password" htmlFor="new-password" hint="At least 8 characters, not too common.">
              <Input
                id="new-password"
                type="password"
                required
                autoComplete="new-password"
                value={next}
                onChange={(e) => setNext(e.target.value)}
              />
            </Field>
            <Button type="submit" disabled={change.isPending}>
              Change password
            </Button>
          </form>
        </Card>
      </div>
    </>
  );
}
