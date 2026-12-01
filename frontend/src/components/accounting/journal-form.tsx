"use client";

import { useMutation } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import { Button, ErrorNotice, Field, Input, Select, Table, Td } from "@/components/ui";
import { checkDraft, formatAmount, useAccounts, type DraftLine, type Journal } from "@/lib/accounting";
import { api } from "@/lib/api";
import { useBranches } from "@/lib/catalog";
import { qatarToday } from "@/lib/delivery";

const EMPTY: DraftLine = { account: "", debit: "", credit: "", description: "", branch: "" };

function fromJournal(j: Journal | undefined): DraftLine[] {
  if (!j?.lines?.length) return [{ ...EMPTY }, { ...EMPTY }];
  const strip = (v: string) => (/^0(\.0+)?$/.test(v) ? "" : v.replace(/\.?0+$/, ""));
  return j.lines.map((l) => ({
    account: l.account,
    debit: strip(l.debit),
    credit: strip(l.credit),
    description: l.description,
    branch: l.branch ?? "",
  }));
}

/** Create or change a manual draft. The backend validates and saves; posting is separate. */
export function JournalForm({ journal, onSaved }: { journal?: Journal; onSaved: (j: Journal) => void }) {
  const accounts = useAccounts({ manual: "true" });
  const branches = useBranches();
  const [date, setDate] = useState(journal?.date ?? qatarToday());
  const [memo, setMemo] = useState(journal?.memo ?? "");
  const [lines, setLines] = useState<DraftLine[]>(fromJournal(journal));
  const check = checkDraft(lines);
  const save = useMutation({
    mutationFn: (body: unknown) =>
      journal
        ? api<Journal>(`/accounting/journals/${journal.id}/`, { method: "PUT", body })
        : api<Journal>("/accounting/journals/", { method: "POST", body }),
    onSuccess: onSaved,
  });
  function update(i: number, patch: Partial<DraftLine>) {
    setLines(lines.map((l, j) => (j === i ? { ...l, ...patch } : l)));
  }
  function submit(e: FormEvent) {
    e.preventDefault();
    const used = lines.filter((l) => l.account || l.debit.trim() || l.credit.trim());
    save.mutate({
      date,
      memo: memo.trim(),
      lines: used.map((l) => ({
        account: l.account,
        debit: l.debit.trim() || "0",
        credit: l.credit.trim() || "0",
        description: l.description.trim(),
        branch: l.branch || null,
      })),
    });
  }
  return (
    <form className="space-y-4" onSubmit={submit}>
      {save.error ? <ErrorNotice error={save.error} /> : null}
      <div className="grid gap-3 sm:grid-cols-3">
        <Field label="Date" htmlFor="jf-date">
          <Input id="jf-date" type="date" value={date} onChange={(e) => setDate(e.target.value)} required />
        </Field>
        <div className="sm:col-span-2">
          <Field label="Memo" htmlFor="jf-memo">
            <Input id="jf-memo" value={memo} maxLength={300} onChange={(e) => setMemo(e.target.value)} required />
          </Field>
        </div>
      </div>
      <Table head={["Account", "Debit", "Credit", "Description", "Branch", ""]}>
        {lines.map((l, i) => (
          <tr key={i}>
            <Td>
              <Select aria-label={`Account, line ${i + 1}`} value={l.account} onChange={(e) => update(i, { account: e.target.value })}>
                <option value="">Choose…</option>
                {(accounts.data ?? []).map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.code} {a.name}
                  </option>
                ))}
              </Select>
            </Td>
            <Td>
              <Input aria-label={`Debit, line ${i + 1}`} inputMode="decimal" value={l.debit} onChange={(e) => update(i, { debit: e.target.value })} />
            </Td>
            <Td>
              <Input aria-label={`Credit, line ${i + 1}`} inputMode="decimal" value={l.credit} onChange={(e) => update(i, { credit: e.target.value })} />
            </Td>
            <Td>
              <Input aria-label={`Description, line ${i + 1}`} value={l.description} onChange={(e) => update(i, { description: e.target.value })} />
            </Td>
            <Td>
              <Select aria-label={`Branch, line ${i + 1}`} value={l.branch} onChange={(e) => update(i, { branch: e.target.value })}>
                <option value="">—</option>
                {(branches.data ?? []).map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.code}
                  </option>
                ))}
              </Select>
            </Td>
            <Td>
              {lines.length > 2 ? (
                <button type="button" className="text-sm text-danger hover:underline" onClick={() => setLines(lines.filter((_, j) => j !== i))}>
                  Remove
                </button>
              ) : null}
            </Td>
          </tr>
        ))}
      </Table>
      <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
        <Button type="button" variant="secondary" onClick={() => setLines([...lines, { ...EMPTY }])}>
          Add line
        </Button>
        <p data-testid="draft-totals">
          Debits {formatAmount(check.debit)} · Credits {formatAmount(check.credit)}
          {check.balanced ? (
            <span className="ml-2 text-success">Balanced</span>
          ) : (
            <span className="ml-2 text-danger">Difference {formatAmount(check.difference, { brackets: false })}</span>
          )}
        </p>
      </div>
      {check.problems.length ? (
        <ul className="list-disc pl-5 text-xs text-muted">
          {check.problems.map((p) => (
            <li key={p}>{p}</li>
          ))}
        </ul>
      ) : null}
      <p className="text-xs text-muted">
        Inventory, receivables, payables and goods-received accounts are posted only from their documents, so they are not offered here.
      </p>
      <Button type="submit" disabled={save.isPending || !memo.trim()}>
        Save draft
      </Button>
    </form>
  );
}
