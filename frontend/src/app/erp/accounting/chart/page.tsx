"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import { AccountingNav } from "@/components/accounting/nav";
import { Badge, Button, Card, ErrorNotice, Field, Input, Loading, PageHeader, Select, Table, Td } from "@/components/ui";
import { CATEGORIES, useAccounts, type Account } from "@/lib/accounting";
import { api } from "@/lib/api";
import { qatarToday } from "@/lib/delivery";
import { canOrganizationWide } from "@/lib/permissions";
import { useMe } from "@/lib/session";

type CurrentMapping = { key: string; label: string; account_id: string | null; account_code: string; account_name: string; effective_from: string | null };

const BLANK = { code: "", name: "", name_ar: "", category: "expense", description: "", is_active: true };

function AccountEditor({ account, onDone }: { account: Account | null; onDone: () => void }) {
  const [values, setValues] = useState(
    account
      ? { code: account.code, name: account.name, name_ar: account.name_ar, category: account.category, description: account.description, is_active: account.is_active }
      : BLANK,
  );
  const save = useMutation({
    mutationFn: () =>
      account
        ? api(`/accounting/accounts/${account.id}/`, { method: "PATCH", body: values })
        : api("/accounting/accounts/", { method: "POST", body: values }),
    onSuccess: onDone,
  });
  function submit(e: FormEvent) {
    e.preventDefault();
    save.mutate();
  }
  return (
    <form className="mb-4 space-y-3 rounded-md border border-border p-3" onSubmit={submit}>
      {save.error ? <ErrorNotice error={save.error} /> : null}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Field label="Code" htmlFor="acc-code">
          <Input id="acc-code" value={values.code} onChange={(e) => setValues({ ...values, code: e.target.value })} required />
        </Field>
        <Field label="Name" htmlFor="acc-name">
          <Input id="acc-name" value={values.name} onChange={(e) => setValues({ ...values, name: e.target.value })} required />
        </Field>
        <Field label="Arabic name" htmlFor="acc-name-ar">
          <Input id="acc-name-ar" dir="rtl" value={values.name_ar} onChange={(e) => setValues({ ...values, name_ar: e.target.value })} />
        </Field>
        <Field label="Category" htmlFor="acc-category">
          <Select id="acc-category" value={values.category} onChange={(e) => setValues({ ...values, category: e.target.value })}>
            {CATEGORIES.map(([v, l]) => (
              <option key={v} value={v}>
                {l}
              </option>
            ))}
          </Select>
        </Field>
      </div>
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={values.is_active} onChange={(e) => setValues({ ...values, is_active: e.target.checked })} />
        Active
      </label>
      <span className="flex gap-2">
        <Button type="submit" disabled={save.isPending}>
          Save
        </Button>
        <Button type="button" variant="secondary" onClick={onDone}>
          Back
        </Button>
      </span>
    </form>
  );
}

function Mappings({ accounts, canManage }: { accounts: Account[]; canManage: boolean }) {
  const client = useQueryClient();
  const current = useQuery({
    queryKey: ["/accounting/mappings/current/"],
    queryFn: () => api<{ date: string; mappings: CurrentMapping[] }>("/accounting/mappings/current/"),
  });
  const [editing, setEditing] = useState<string | null>(null);
  const [account, setAccount] = useState("");
  const [from, setFrom] = useState(qatarToday());
  const add = useMutation({
    mutationFn: () => api("/accounting/mappings/", { method: "POST", body: { key: editing, account, effective_from: from } }),
    onSuccess: () => {
      setEditing(null);
      void client.invalidateQueries({ queryKey: ["/accounting/mappings/current/"] });
    },
  });
  return (
    <Card title="Posting rules">
      <p className="mb-3 text-sm text-muted">
        The account each automatic posting uses. A change applies from a date; earlier journals keep the accounts they were posted with.
      </p>
      {!current.data ? (
        <Loading />
      ) : (
        <Table head={["Rule", "Account", "Since", ""]}>
          {current.data.mappings.map((m) => (
            <tr key={m.key}>
              <Td>{m.label}</Td>
              <Td>
                {editing === m.key ? (
                  <form
                    className="flex flex-wrap items-end gap-2"
                    onSubmit={(e) => {
                      e.preventDefault();
                      add.mutate();
                    }}
                  >
                    {add.error ? <ErrorNotice error={add.error} /> : null}
                    <Select aria-label="New account" value={account} onChange={(e) => setAccount(e.target.value)} required>
                      <option value="">Choose…</option>
                      {accounts
                        .filter((a) => a.is_active)
                        .map((a) => (
                          <option key={a.id} value={a.id}>
                            {a.code} {a.name}
                          </option>
                        ))}
                    </Select>
                    <Input aria-label="From" type="date" value={from} onChange={(e) => setFrom(e.target.value)} required />
                    <Button type="submit" disabled={add.isPending}>
                      Save
                    </Button>
                    <Button type="button" variant="secondary" onClick={() => setEditing(null)}>
                      Back
                    </Button>
                  </form>
                ) : m.account_id ? (
                  <>
                    <span className="font-mono text-xs">{m.account_code}</span> {m.account_name}
                  </>
                ) : (
                  <span className="text-danger">Not set</span>
                )}
              </Td>
              <Td className="text-xs">{m.effective_from ?? "—"}</Td>
              <Td>
                {canManage && editing !== m.key ? (
                  <button
                    type="button"
                    className="text-sm text-blue hover:underline"
                    onClick={() => {
                      setEditing(m.key);
                      setAccount(m.account_id ?? "");
                    }}
                  >
                    Change
                  </button>
                ) : null}
              </Td>
            </tr>
          ))}
        </Table>
      )}
    </Card>
  );
}

export default function ChartPage() {
  const { data: me } = useMe();
  const client = useQueryClient();
  const accounts = useAccounts();
  const [editing, setEditing] = useState<Account | "new" | null>(null);
  const canManage = canOrganizationWide(me, "accounting.manage");
  const done = () => {
    setEditing(null);
    void client.invalidateQueries({ queryKey: ["/accounting/accounts/"] });
  };
  return (
    <>
      <PageHeader
        title="Chart of accounts"
        description="A starting chart for review by the business's accountant. Control accounts are posted only from their documents."
      />
      <AccountingNav />
      <div className="space-y-6">
        <Card
          title="Accounts"
          actions={
            canManage && !editing ? (
              <Button variant="secondary" onClick={() => setEditing("new")}>
                Add account
              </Button>
            ) : null
          }
        >
          {editing ? <AccountEditor account={editing === "new" ? null : editing} onDone={done} /> : null}
          {!accounts.data ? (
            <Loading />
          ) : (
            <Table head={["Code", "Name", "Category", "Type", ""]}>
              {accounts.data.map((a) => (
                <tr key={a.id}>
                  <Td className="font-mono text-xs">{a.code}</Td>
                  <Td>
                    {a.name}
                    {a.name_ar ? (
                      <span className="block text-xs text-muted" dir="rtl">
                        {a.name_ar}
                      </span>
                    ) : null}
                  </Td>
                  <Td>
                    {a.category_label} {a.is_control ? <Badge tone="info">control</Badge> : null}{" "}
                    {!a.is_active ? <Badge tone="danger">inactive</Badge> : null}
                  </Td>
                  <Td className="capitalize">{a.type}</Td>
                  <Td>
                    {canManage ? (
                      <button type="button" className="text-sm text-blue hover:underline" onClick={() => setEditing(a)}>
                        Edit
                      </button>
                    ) : null}
                  </Td>
                </tr>
              ))}
            </Table>
          )}
        </Card>
        {accounts.data ? <Mappings accounts={accounts.data} canManage={canManage} /> : null}
      </div>
    </>
  );
}
