"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { AccountingNav, Amount } from "@/components/accounting/nav";
import { Badge, Button, Card, EmptyState, ErrorNotice, Field, Input, Loading, PageHeader, Select, Table, Td } from "@/components/ui";
import { formatAmount, useAccounts, useCashBank } from "@/lib/accounting";
import { api } from "@/lib/api";
import { qatarToday } from "@/lib/delivery";
import { canOrganizationWide } from "@/lib/permissions";
import { useMe } from "@/lib/session";

type StatementLine = {
  id: string;
  date: string;
  description: string;
  reference: string;
  amount: string;
  matched_line: number | null;
  matched_journal: string;
};

type Reconciliation = {
  name: string;
  as_of: string;
  book_balance: string;
  statement_balance: string;
  difference: string;
  unmatched_book_total: string;
  unmatched_statement_total: string;
  explained: boolean;
  unmatched_book: { id: number; date: string; number: string; memo: string; reference: string; amount: string }[];
  unmatched_statement: StatementLine[];
};

const AMOUNT_SIGNED = /^-?\d+(?:\.\d{1,2})?$/;

function NewCashBank({ onDone }: { onDone: () => void }) {
  const accounts = useAccounts({ category: "cash_bank" });
  const [v, setV] = useState({ name: "", kind: "bank", account: "", bank_name: "", account_reference: "" });
  const save = useMutation({
    mutationFn: () => api("/accounting/cash-bank-accounts/", { method: "POST", body: v }),
    onSuccess: onDone,
  });
  return (
    <form
      className="mb-4 grid gap-3 rounded-md border border-border p-3 sm:grid-cols-2 lg:grid-cols-5"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      {save.error ? (
        <div className="sm:col-span-2 lg:col-span-5">
          <ErrorNotice error={save.error} />
        </div>
      ) : null}
      <Field label="Name" htmlFor="cb-name">
        <Input id="cb-name" value={v.name} onChange={(e) => setV({ ...v, name: e.target.value })} required />
      </Field>
      <Field label="Kind" htmlFor="cb-kind">
        <Select id="cb-kind" value={v.kind} onChange={(e) => setV({ ...v, kind: e.target.value })}>
          <option value="bank">Bank</option>
          <option value="cash">Cash</option>
          <option value="clearing">Clearing</option>
        </Select>
      </Field>
      <Field label="Ledger account" htmlFor="cb-account">
        <Select id="cb-account" value={v.account} onChange={(e) => setV({ ...v, account: e.target.value })} required>
          <option value="">Choose…</option>
          {(accounts.data ?? []).map((a) => (
            <option key={a.id} value={a.id}>
              {a.code} {a.name}
            </option>
          ))}
        </Select>
      </Field>
      <Field label="Bank" htmlFor="cb-bank">
        <Input id="cb-bank" value={v.bank_name} onChange={(e) => setV({ ...v, bank_name: e.target.value })} />
      </Field>
      <Field label="Account no. (last digits)" htmlFor="cb-ref">
        <Input id="cb-ref" value={v.account_reference} onChange={(e) => setV({ ...v, account_reference: e.target.value })} />
      </Field>
      <span className="flex gap-2">
        <Button type="submit" disabled={save.isPending}>
          Add account
        </Button>
        <Button type="button" variant="secondary" onClick={onDone}>
          Back
        </Button>
      </span>
    </form>
  );
}

function AddStatementLines({ cashBank, onDone }: { cashBank: string; onDone: () => void }) {
  const blank = { date: qatarToday(), description: "", reference: "", amount: "" };
  const [lines, setLines] = useState([blank]);
  const bad = lines.some((l) => !AMOUNT_SIGNED.test(l.amount.trim()) || !l.description.trim());
  const save = useMutation({
    mutationFn: () => api("/accounting/statement-lines/", { method: "POST", body: { cash_bank: cashBank, lines } }),
    onSuccess: onDone,
  });
  const set = (i: number, patch: Partial<typeof blank>) => setLines(lines.map((l, j) => (j === i ? { ...l, ...patch } : l)));
  return (
    <form
      className="mb-4 space-y-2 rounded-md border border-border p-3"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <p className="text-sm text-muted">Copy lines from the bank statement. Money in is positive, money out negative.</p>
      {save.error ? <ErrorNotice error={save.error} /> : null}
      {lines.map((l, i) => (
        <div key={i} className="grid gap-2 sm:grid-cols-4">
          <Input aria-label={`Line ${i + 1} date`} type="date" value={l.date} onChange={(e) => set(i, { date: e.target.value })} required />
          <Input aria-label={`Line ${i + 1} description`} placeholder="Description" value={l.description} onChange={(e) => set(i, { description: e.target.value })} required />
          <Input aria-label={`Line ${i + 1} reference`} placeholder="Reference" value={l.reference} onChange={(e) => set(i, { reference: e.target.value })} />
          <Input aria-label={`Line ${i + 1} amount`} placeholder="-120.00" inputMode="decimal" value={l.amount} onChange={(e) => set(i, { amount: e.target.value })} required />
        </div>
      ))}
      <span className="flex gap-2">
        <Button type="button" variant="secondary" onClick={() => setLines([...lines, { ...blank, date: lines[lines.length - 1].date }])}>
          Another line
        </Button>
        <Button type="submit" disabled={save.isPending || bad}>
          Add {lines.length} line{lines.length === 1 ? "" : "s"}
        </Button>
        <Button type="button" variant="secondary" onClick={onDone}>
          Back
        </Button>
      </span>
    </form>
  );
}

export default function BankPage() {
  const { data: me } = useMe();
  const client = useQueryClient();
  const cashBank = useCashBank();
  const [selected, setSelected] = useState("");
  const [asOf, setAsOf] = useState(qatarToday());
  const [adding, setAdding] = useState<"account" | "lines" | null>(null);
  const [picking, setPicking] = useState<string | null>(null);
  const current = selected || cashBank.data?.find((c) => c.kind === "bank")?.id || cashBank.data?.[0]?.id || "";
  const recon = useQuery({
    queryKey: ["/accounting/bank-reconciliation/", current, asOf],
    queryFn: () => api<Reconciliation>("/accounting/bank-reconciliation/", { params: { cash_bank: current, as_of: asOf } }),
    enabled: Boolean(current),
  });
  const matched = useQuery({
    queryKey: ["/accounting/statement-lines/", current, "matched"],
    queryFn: () => api<StatementLine[]>("/accounting/statement-lines/", { params: { cash_bank: current, matched: "true" } }),
    enabled: Boolean(current),
  });
  const refresh = () => {
    void client.invalidateQueries({ queryKey: ["/accounting/bank-reconciliation/"] });
    void client.invalidateQueries({ queryKey: ["/accounting/statement-lines/"] });
    void client.invalidateQueries({ queryKey: ["/accounting/cash-bank-accounts/"] });
  };
  const match = useMutation({
    mutationFn: ({ line, journalLine }: { line: string; journalLine: number }) =>
      api(`/accounting/statement-lines/${line}/match/`, { method: "POST", body: { journal_line: journalLine } }),
    onSuccess: () => {
      setPicking(null);
      refresh();
    },
  });
  const unmatch = useMutation({
    mutationFn: (line: string) => api(`/accounting/statement-lines/${line}/unmatch/`, { method: "POST" }),
    onSuccess: refresh,
  });
  const canManage = canOrganizationWide(me, "accounting.manage");
  const canPay = canOrganizationWide(me, "accounting.record_payment");
  const r = recon.data;
  const pickingLine = r?.unmatched_statement.find((s) => s.id === picking);
  return (
    <>
      <PageHeader
        title="Bank reconciliation"
        description="Match the bank's statement to the ledger. Matching links the two lines and never changes a posted journal."
      />
      <AccountingNav />
      <div className="space-y-6">
        <Card
          title="Cash and bank accounts"
          actions={
            canManage && !adding ? (
              <Button variant="secondary" onClick={() => setAdding("account")}>
                Add account
              </Button>
            ) : null
          }
        >
          {adding === "account" ? (
            <NewCashBank
              onDone={() => {
                setAdding(null);
                refresh();
              }}
            />
          ) : null}
          {!cashBank.data ? (
            <Loading />
          ) : (
            <Table head={["Name", "Kind", "Ledger account", "Bank", ""]}>
              {cashBank.data.map((c) => (
                <tr key={c.id} className={c.id === current ? "bg-background" : undefined}>
                  <Td>{c.name}</Td>
                  <Td>{c.kind}</Td>
                  <Td>
                    <span className="font-mono text-xs">{c.account_code}</span> {c.account_name}
                  </Td>
                  <Td>{[c.bank_name, c.account_reference].filter(Boolean).join(" · ") || "—"}</Td>
                  <Td>
                    {c.id === current ? (
                      <Badge tone="info">Reconciling</Badge>
                    ) : (
                      <button type="button" className="text-sm text-blue hover:underline" onClick={() => setSelected(c.id)}>
                        Reconcile
                      </button>
                    )}
                  </Td>
                </tr>
              ))}
            </Table>
          )}
        </Card>

        {current ? (
          <Card
            title={r ? `${r.name} as of ${r.as_of}` : "Reconciliation"}
            actions={
              <span className="flex items-end gap-2">
                <Field label="As of" htmlFor="bank-asof">
                  <Input id="bank-asof" type="date" value={asOf} onChange={(e) => setAsOf(e.target.value)} />
                </Field>
                {canPay && !adding ? (
                  <Button variant="secondary" onClick={() => setAdding("lines")}>
                    Add statement lines
                  </Button>
                ) : null}
              </span>
            }
          >
            {adding === "lines" ? (
              <AddStatementLines
                cashBank={current}
                onDone={() => {
                  setAdding(null);
                  refresh();
                }}
              />
            ) : null}
            {match.error ? <ErrorNotice error={match.error} /> : null}
            {unmatch.error ? <ErrorNotice error={unmatch.error} /> : null}
            {!r ? (
              recon.error ? (
                <ErrorNotice error={recon.error} />
              ) : (
                <Loading />
              )
            ) : (
              <>
                <dl className="mb-4 grid gap-3 sm:grid-cols-3" data-testid="bank-summary">
                  <div>
                    <dt className="text-xs text-muted">Ledger balance</dt>
                    <dd className="text-lg">
                      <Amount value={r.book_balance} strong />
                    </dd>
                  </div>
                  <div>
                    <dt className="text-xs text-muted">Statement balance</dt>
                    <dd className="text-lg">
                      <Amount value={r.statement_balance} strong />
                    </dd>
                  </div>
                  <div>
                    <dt className="text-xs text-muted">Difference</dt>
                    <dd className="text-lg">
                      <Amount value={r.difference} strong />{" "}
                      <Badge tone={r.explained ? "success" : "danger"}>{r.explained ? "explained by open items" : "not explained"}</Badge>
                    </dd>
                  </div>
                </dl>
                <div className="grid gap-6 lg:grid-cols-2">
                  <div>
                    <h3 className="mb-2 font-medium">
                      On the statement, not matched <span className="text-sm text-muted">({formatAmount(r.unmatched_statement_total)})</span>
                    </h3>
                    {r.unmatched_statement.length === 0 ? (
                      <EmptyState>Every statement line is matched.</EmptyState>
                    ) : (
                      <Table head={["Date", "Description", "Amount", ""]}>
                        {r.unmatched_statement.map((s) => (
                          <tr key={s.id} className={s.id === picking ? "bg-background" : undefined}>
                            <Td className="whitespace-nowrap">{s.date}</Td>
                            <Td>
                              <bdi>{s.description}</bdi>
                              {s.reference ? <span className="block font-mono text-xs text-muted">{s.reference}</span> : null}
                            </Td>
                            <Td className="text-right">
                              <Amount value={s.amount} />
                            </Td>
                            <Td>
                              {canPay ? (
                                <button type="button" className="text-sm text-blue hover:underline" onClick={() => setPicking(s.id === picking ? null : s.id)}>
                                  {s.id === picking ? "Cancel" : "Match"}
                                </button>
                              ) : null}
                            </Td>
                          </tr>
                        ))}
                      </Table>
                    )}
                  </div>
                  <div>
                    <h3 className="mb-2 font-medium">
                      In the ledger, not on the statement <span className="text-sm text-muted">({formatAmount(r.unmatched_book_total)})</span>
                    </h3>
                    {pickingLine ? (
                      <p className="mb-2 text-sm text-blue">Pick the ledger line for {formatAmount(pickingLine.amount)}. Amounts must agree.</p>
                    ) : null}
                    {r.unmatched_book.length === 0 ? (
                      <EmptyState>Nothing open in the ledger.</EmptyState>
                    ) : (
                      <Table head={["Date", "Journal", "Memo", "Amount", ""]}>
                        {r.unmatched_book.map((b) => (
                          <tr key={b.id}>
                            <Td className="whitespace-nowrap">{b.date}</Td>
                            <Td className="font-mono text-xs">{b.number}</Td>
                            <Td>
                              <bdi>{b.memo}</bdi>
                              {b.reference ? <span className="block font-mono text-xs text-muted">{b.reference}</span> : null}
                            </Td>
                            <Td className="text-right">
                              <Amount value={b.amount} />
                            </Td>
                            <Td>
                              {pickingLine ? (
                                <Button
                                  variant="secondary"
                                  disabled={match.isPending}
                                  onClick={() => match.mutate({ line: pickingLine.id, journalLine: b.id })}
                                >
                                  Match
                                </Button>
                              ) : null}
                            </Td>
                          </tr>
                        ))}
                      </Table>
                    )}
                  </div>
                </div>
                {matched.data && matched.data.length ? (
                  <div className="mt-6">
                    <h3 className="mb-2 font-medium">Matched</h3>
                    <Table head={["Date", "Description", "Amount", "Journal", ""]}>
                      {matched.data.map((s) => (
                        <tr key={s.id}>
                          <Td className="whitespace-nowrap">{s.date}</Td>
                          <Td>
                            <bdi>{s.description}</bdi>
                          </Td>
                          <Td className="text-right">
                            <Amount value={s.amount} />
                          </Td>
                          <Td className="font-mono text-xs">{s.matched_journal}</Td>
                          <Td>
                            {canPay ? (
                              <button type="button" className="text-sm text-danger hover:underline" onClick={() => unmatch.mutate(s.id)}>
                                Unmatch
                              </button>
                            ) : null}
                          </Td>
                        </tr>
                      ))}
                    </Table>
                  </div>
                ) : null}
              </>
            )}
          </Card>
        ) : null}
      </div>
    </>
  );
}
