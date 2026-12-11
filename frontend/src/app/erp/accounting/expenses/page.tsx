"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import { AccountingNav, Amount } from "@/components/accounting/nav";
import { Pager, usePageInRange } from "@/components/erp/pager";
import { Badge, Button, Card, EmptyState, ErrorNotice, Field, Input, Loading, PageHeader, Select, Table, Td } from "@/components/ui";
import { isAmount, useAccounts, useCashBank } from "@/lib/accounting";
import { api, type Paginated } from "@/lib/api";
import { useBranches } from "@/lib/catalog";
import { qatarToday } from "@/lib/delivery";
import { canOrganizationWide } from "@/lib/permissions";
import { useMe } from "@/lib/session";
import { useUrlPage } from "@/lib/url-state";

type Expense = {
  id: string;
  number: string;
  date: string;
  account_code: string;
  account_name: string;
  paid_from_name: string;
  amount: string;
  description: string;
  reference: string;
  status: "posted" | "voided";
  journal: string | null;
  journal_number: string;
  void_reason: string;
};

function NewExpense({ onDone }: { onDone: () => void }) {
  const accounts = useAccounts({ manual: "true" });
  const cashBank = useCashBank();
  const branches = useBranches();
  const [v, setV] = useState({ date: qatarToday(), account: "", paid_from: "", branch: "", amount: "", description: "", reference: "" });
  const save = useMutation({
    mutationFn: () => api("/accounting/expenses/", { method: "POST", body: { ...v, branch: v.branch || null } }),
    onSuccess: onDone,
  });
  const expenseAccounts = (accounts.data ?? []).filter((a) => ["expense", "cost_of_sales", "current_asset", "fixed_asset"].includes(a.category));
  return (
    <form
      className="mb-4 space-y-3 rounded-md border border-border p-3"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      {save.error ? <ErrorNotice error={save.error} /> : null}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Field label="Date" htmlFor="ex-date">
          <Input id="ex-date" type="date" value={v.date} onChange={(e) => setV({ ...v, date: e.target.value })} required />
        </Field>
        <Field label="Expense account" htmlFor="ex-account">
          <Select id="ex-account" value={v.account} onChange={(e) => setV({ ...v, account: e.target.value })} required>
            <option value="">Choose…</option>
            {expenseAccounts.map((a) => (
              <option key={a.id} value={a.id}>
                {a.code} {a.name}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Paid from" htmlFor="ex-paid">
          <Select id="ex-paid" value={v.paid_from} onChange={(e) => setV({ ...v, paid_from: e.target.value })} required>
            <option value="">Choose…</option>
            {(cashBank.data ?? []).filter((c) => c.is_active).map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Branch" htmlFor="ex-branch">
          <Select id="ex-branch" value={v.branch} onChange={(e) => setV({ ...v, branch: e.target.value })}>
            <option value="">—</option>
            {(branches.data ?? []).map((b) => (
              <option key={b.id} value={b.id}>
                {b.code} {b.name}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Amount (QAR)" htmlFor="ex-amount" error={v.amount && !isAmount(v.amount) ? "Enter an amount" : undefined}>
          <Input id="ex-amount" inputMode="decimal" value={v.amount} onChange={(e) => setV({ ...v, amount: e.target.value })} required />
        </Field>
        <div className="lg:col-span-2">
          <Field label="Description" htmlFor="ex-description">
            <Input id="ex-description" value={v.description} onChange={(e) => setV({ ...v, description: e.target.value })} required />
          </Field>
        </div>
        <Field label="Reference" htmlFor="ex-reference">
          <Input id="ex-reference" value={v.reference} onChange={(e) => setV({ ...v, reference: e.target.value })} />
        </Field>
      </div>
      <span className="flex gap-2">
        <Button type="submit" disabled={save.isPending}>
          Record expense
        </Button>
        <Button type="button" variant="secondary" onClick={onDone}>
          Back
        </Button>
      </span>
    </form>
  );
}

export default function ExpensesPage() {
  const { data: me } = useMe();
  const client = useQueryClient();
  const [adding, setAdding] = useState(false);
  const [page, setPage] = useUrlPage();
  const [voiding, setVoiding] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const expenses = useQuery({ placeholderData: keepPreviousData,
    queryKey: ["/accounting/expenses/", page],
    queryFn: () => api<Paginated<Expense>>("/accounting/expenses/", { params: { page: String(page) } }),
  });
  usePageInRange(expenses, page, setPage);
  const refresh = () => void client.invalidateQueries({ queryKey: ["/accounting/expenses/"] });
  const voidIt = useMutation({
    mutationFn: () => api(`/accounting/expenses/${voiding}/void/`, { method: "POST", body: { reason } }),
    onSuccess: () => {
      setVoiding(null);
      setReason("");
      refresh();
    },
  });
  const canPay = canOrganizationWide(me, "accounting.record_payment");
  return (
    <>
      <PageHeader title="Expenses" description="Paid from a cash or bank account and posted at once. A mistake is voided with a reversing journal." />
      <AccountingNav />
      <Card
        actions={
          canPay && !adding ? (
            <Button variant="secondary" onClick={() => setAdding(true)}>
              Record expense
            </Button>
          ) : null
        }
      >
        {adding ? (
          <NewExpense
            onDone={() => {
              setAdding(false);
              refresh();
            }}
          />
        ) : null}
        {voidIt.error ? <ErrorNotice error={voidIt.error} /> : null}
        {!expenses.data ? (
          <Loading />
        ) : expenses.data.results.length === 0 ? (
          <EmptyState>No expenses yet.</EmptyState>
        ) : (
          <>
            <Table stale={expenses.isPlaceholderData} head={["Number", "Date", "Account", "Description", "Paid from", "Amount", "Status", ""]}>
              {expenses.data.results.map((x) => (
                <tr key={x.id}>
                  <Td className="font-mono text-xs">
                    {x.journal ? (
                      <Link className="text-blue hover:underline" href={`/erp/accounting/journals/${x.journal}`}>
                        {x.number}
                      </Link>
                    ) : (
                      x.number
                    )}
                  </Td>
                  <Td className="whitespace-nowrap">{x.date}</Td>
                  <Td>
                    <span className="font-mono text-xs">{x.account_code}</span> {x.account_name}
                  </Td>
                  <Td>
                    <bdi>{x.description}</bdi>
                    {x.void_reason ? <span className="block text-xs text-danger">{x.void_reason}</span> : null}
                  </Td>
                  <Td>{x.paid_from_name}</Td>
                  <Td className="text-right">
                    <Amount value={x.amount} />
                  </Td>
                  <Td>
                    <Badge tone={x.status === "posted" ? "success" : "danger"}>{x.status}</Badge>
                  </Td>
                  <Td>
                    {canPay && x.status === "posted" ? (
                      voiding === x.id ? (
                        <form
                          className="flex gap-2"
                          onSubmit={(e) => {
                            e.preventDefault();
                            voidIt.mutate();
                          }}
                        >
                          <Input aria-label="Reason" value={reason} onChange={(e) => setReason(e.target.value)} required />
                          <Button type="submit" disabled={voidIt.isPending}>
                            Void
                          </Button>
                        </form>
                      ) : (
                        <button type="button" className="text-sm text-danger hover:underline" onClick={() => setVoiding(x.id)}>
                          Void
                        </button>
                      )
                    ) : null}
                  </Td>
                </tr>
              ))}
            </Table>
            <Pager page={page} count={expenses.data.count} onChange={setPage} />
          </>
        )}
      </Card>
    </>
  );
}
