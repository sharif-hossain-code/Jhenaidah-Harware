"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState, type ReactNode } from "react";

import { AccountingNav, Amount } from "@/components/accounting/nav";
import { Badge, Card, EmptyState, ErrorNotice, Field, Input, Loading, PageHeader, Select, Table, Td } from "@/components/ui";
import { monthStart, sourceLabel, useAccounts } from "@/lib/accounting";
import { api, type Paginated } from "@/lib/api";
import { useBranches } from "@/lib/catalog";
import { qatarToday } from "@/lib/delivery";
import { useSuppliers } from "@/lib/inventory";
import type { Customer } from "@/lib/types";

type AccountRow = { id: string; code: string; name: string; type: string; category: string };
type AmountRow = AccountRow & { amount: string };
type Section = { category: string; label: string; rows: AmountRow[]; total: string };

const TABS = [
  ["trial", "Trial balance"],
  ["pl", "Profit and loss"],
  ["bs", "Balance sheet"],
  ["gl", "General ledger"],
  ["ageing", "Ageing"],
  ["statement", "Statements"],
  ["recon", "Reconciliation"],
] as const;
type Tab = (typeof TABS)[number][0];

function useReport<T>(path: string, params: Record<string, string>, enabled = true) {
  return useQuery({
    queryKey: [path, params],
    queryFn: () => api<T>(path, { params }),
    enabled,
  });
}

function Result<T>({ query, children }: { query: { data?: T; error: unknown; isPending: boolean; fetchStatus: string }; children: (data: T) => ReactNode }) {
  if (query.error) return <ErrorNotice error={query.error} />;
  if (query.data) return <>{children(query.data)}</>;
  if (query.fetchStatus === "idle") return null;
  return <Loading />;
}

function Range({ from, to, setFrom, setTo }: { from: string; to: string; setFrom: (v: string) => void; setTo: (v: string) => void }) {
  return (
    <>
      <Field label="From" htmlFor="rep-from">
        <Input id="rep-from" type="date" value={from} onChange={(e) => setFrom(e.target.value)} />
      </Field>
      <Field label="To" htmlFor="rep-to">
        <Input id="rep-to" type="date" value={to} onChange={(e) => setTo(e.target.value)} />
      </Field>
    </>
  );
}

function Balanced({ ok, yes = "Balanced", no = "Out of balance" }: { ok: boolean; yes?: string; no?: string }) {
  return (
    <span data-testid="report-check">
      <Badge tone={ok ? "success" : "danger"}>{ok ? yes : no}</Badge>
    </span>
  );
}

function TrialBalance({ from, to }: { from: string; to: string }) {
  type TB = {
    rows: (AccountRow & Record<"opening_debit" | "opening_credit" | "debit" | "credit" | "closing_debit" | "closing_credit", string>)[];
    totals: Record<string, string>;
    balanced: boolean;
  };
  const q = useReport<TB>("/accounting/reports/trial-balance/", { date_from: from, date_to: to });
  return (
    <Result query={q}>
      {(d) => (
        <>
          <p className="mb-3">
            <Balanced ok={d.balanced} />
          </p>
          <Table head={["Account", "Opening Dr", "Opening Cr", "Debit", "Credit", "Closing Dr", "Closing Cr"]}>
            {d.rows.map((r) => (
              <tr key={r.id}>
                <Td>
                  <span className="font-mono text-xs">{r.code}</span> {r.name}
                </Td>
                {(["opening_debit", "opening_credit", "debit", "credit", "closing_debit", "closing_credit"] as const).map((k) => (
                  <Td key={k} className="text-right">
                    <Amount value={r[k]} />
                  </Td>
                ))}
              </tr>
            ))}
            <tr className="border-t-2 border-border font-semibold">
              <Td>Total</Td>
              {["opening_debit", "opening_credit", "debit", "credit", "closing_debit", "closing_credit"].map((k) => (
                <Td key={k} className="text-right">
                  <Amount value={d.totals[k]} strong />
                </Td>
              ))}
            </tr>
          </Table>
        </>
      )}
    </Result>
  );
}

function Sections({ sections }: { sections: Section[] }) {
  return (
    <>
      {sections
        .filter((s) => s.rows.length)
        .map((s) => (
          <div key={s.category} className="mb-4">
            <h3 className="mb-1 font-medium">{s.label}</h3>
            <Table head={["Account", "Amount"]}>
              {s.rows.map((r) => (
                <tr key={r.id}>
                  <Td>
                    <span className="font-mono text-xs">{r.code}</span> {r.name}
                  </Td>
                  <Td className="text-right">
                    <Amount value={r.amount} />
                  </Td>
                </tr>
              ))}
              <tr className="font-semibold">
                <Td>Total {s.label.toLowerCase()}</Td>
                <Td className="text-right">
                  <Amount value={s.total} strong />
                </Td>
              </tr>
            </Table>
          </div>
        ))}
    </>
  );
}

function Totals({ rows }: { rows: [string, string][] }) {
  return (
    <dl className="mt-4 max-w-md divide-y divide-border border-y border-border">
      {rows.map(([label, value]) => (
        <div key={label} className="flex justify-between py-2">
          <dt>{label}</dt>
          <dd>
            <Amount value={value} strong />
          </dd>
        </div>
      ))}
    </dl>
  );
}

function ProfitAndLoss({ from, to }: { from: string; to: string }) {
  const branches = useBranches();
  const [branch, setBranch] = useState("");
  type PL = Record<"revenue" | "cost_of_sales" | "gross_profit" | "other_income" | "expenses" | "net_profit", string> & { sections: Section[] };
  const q = useReport<PL>("/accounting/reports/profit-and-loss/", { date_from: from, date_to: to, branch });
  return (
    <>
      <div className="mb-3 max-w-xs">
        <Field label="Branch (cost centre)" htmlFor="pl-branch">
          <Select id="pl-branch" value={branch} onChange={(e) => setBranch(e.target.value)}>
            <option value="">All branches</option>
            {(branches.data ?? []).map((b) => (
              <option key={b.id} value={b.id}>
                {b.code} {b.name}
              </option>
            ))}
          </Select>
        </Field>
      </div>
      <Result query={q}>
        {(d) => (
          <>
            <Sections sections={d.sections} />
            <Totals
              rows={[
                ["Revenue", d.revenue],
                ["Cost of sales", d.cost_of_sales],
                ["Gross profit", d.gross_profit],
                ["Other income", d.other_income],
                ["Operating expenses", d.expenses],
                ["Net profit", d.net_profit],
              ]}
            />
          </>
        )}
      </Result>
    </>
  );
}

function BalanceSheet({ asOf }: { asOf: string }) {
  type BS = {
    sections: { type: string; label: string; groups: Section[]; total: string }[];
    profit_to_date: string;
    total_assets: string;
    total_liabilities_and_equity: string;
    balanced: boolean;
  };
  const q = useReport<BS>("/accounting/reports/balance-sheet/", { as_of: asOf });
  return (
    <Result query={q}>
      {(d) => (
        <>
          <p className="mb-3">
            <Balanced ok={d.balanced} />
          </p>
          {d.sections.map((s) => (
            <div key={s.type} className="mb-6">
              <h2 className="mb-2 text-lg font-semibold">{s.label}</h2>
              <Sections sections={s.groups} />
              {s.type === "equity" ? (
                <p className="mb-2 flex max-w-md justify-between text-sm">
                  <span>Profit to date (not yet closed to retained earnings)</span>
                  <Amount value={d.profit_to_date} />
                </p>
              ) : null}
              <p className="flex max-w-md justify-between font-semibold">
                <span>Total {s.label.toLowerCase()}</span>
                <Amount value={s.total} strong />
              </p>
            </div>
          ))}
          <Totals
            rows={[
              ["Total assets", d.total_assets],
              ["Total liabilities and equity", d.total_liabilities_and_equity],
            ]}
          />
        </>
      )}
    </Result>
  );
}

function GeneralLedger({ from, to }: { from: string; to: string }) {
  const accounts = useAccounts();
  const [account, setAccount] = useState("");
  type GL = {
    opening: string;
    debit: string;
    credit: string;
    closing: string;
    rows: { line_id: number; journal_id: string; date: string; number: string; memo: string; source_type: string; reference: string; party_name: string; branch: string; debit: string; credit: string; balance: string }[];
  };
  const q = useReport<GL>("/accounting/reports/general-ledger/", { date_from: from, date_to: to, account }, Boolean(account));
  return (
    <>
      <div className="mb-3 max-w-md">
        <Field label="Account" htmlFor="gl-account">
          <Select id="gl-account" value={account} onChange={(e) => setAccount(e.target.value)}>
            <option value="">Choose…</option>
            {(accounts.data ?? []).map((a) => (
              <option key={a.id} value={a.id}>
                {a.code} {a.name}
              </option>
            ))}
          </Select>
        </Field>
      </div>
      {!account ? <EmptyState>Choose an account to see its lines.</EmptyState> : null}
      <Result query={q}>
        {(d) => (
          <Table head={["Date", "Journal", "Source", "Memo", "Branch", "Debit", "Credit", "Balance"]}>
            <tr>
              <Td>{from}</Td>
              <Td>Opening balance</Td>
              <Td>{""}</Td>
              <Td>{""}</Td>
              <Td>{""}</Td>
              <Td>{""}</Td>
              <Td>{""}</Td>
              <Td className="text-right">
                <Amount value={d.opening} />
              </Td>
            </tr>
            {d.rows.map((r) => (
              <tr key={r.line_id}>
                <Td className="whitespace-nowrap">{r.date}</Td>
                <Td className="font-mono text-xs">
                  <Link className="text-blue hover:underline" href={`/erp/accounting/journals/${r.journal_id}`}>
                    {r.number}
                  </Link>
                </Td>
                <Td>{sourceLabel(r.source_type)}</Td>
                <Td>
                  <bdi>{r.memo}</bdi>
                  {r.reference || r.party_name ? (
                    <span className="block text-xs text-muted">{[r.reference, r.party_name].filter(Boolean).join(" · ")}</span>
                  ) : null}
                </Td>
                <Td>{r.branch || "—"}</Td>
                <Td className="text-right">
                  <Amount value={r.debit} />
                </Td>
                <Td className="text-right">
                  <Amount value={r.credit} />
                </Td>
                <Td className="text-right">
                  <Amount value={r.balance} />
                </Td>
              </tr>
            ))}
            <tr className="font-semibold">
              <Td>{to}</Td>
              <Td>Closing balance</Td>
              <Td>{""}</Td>
              <Td>{""}</Td>
              <Td>{""}</Td>
              <Td className="text-right">
                <Amount value={d.debit} strong />
              </Td>
              <Td className="text-right">
                <Amount value={d.credit} strong />
              </Td>
              <Td className="text-right">
                <Amount value={d.closing} strong />
              </Td>
            </tr>
          </Table>
        )}
      </Result>
    </>
  );
}

const BUCKET_LABELS: Record<string, string> = { current: "Not due", "1_30": "1–30 days", "31_60": "31–60", "61_90": "61–90", over_90: "Over 90" };

function Ageing({ asOf }: { asOf: string }) {
  const [side, setSide] = useState("receivable");
  type AG = { buckets: string[]; rows: ({ party_id: string | null; party_name: string } & Record<string, string>)[]; totals: Record<string, string> };
  const q = useReport<AG>("/accounting/reports/ageing/", { side, as_of: asOf });
  return (
    <>
      <div className="mb-3 max-w-xs">
        <Field label="Show" htmlFor="ag-side">
          <Select id="ag-side" value={side} onChange={(e) => setSide(e.target.value)}>
            <option value="receivable">Owed by customers (AR)</option>
            <option value="payable">Owed to suppliers (AP)</option>
          </Select>
        </Field>
      </div>
      <Result query={q}>
        {(d) =>
          d.rows.length === 0 ? (
            <EmptyState>Nothing is outstanding.</EmptyState>
          ) : (
            <Table head={[side === "receivable" ? "Customer" : "Supplier", ...d.buckets.map((b) => BUCKET_LABELS[b] ?? b), "Total"]}>
              {d.rows.map((r) => (
                <tr key={r.party_id ?? r.party_name}>
                  <Td>
                    <bdi>{r.party_name || "—"}</bdi>
                  </Td>
                  {d.buckets.map((b) => (
                    <Td key={b} className="text-right">
                      <Amount value={r[b]} />
                    </Td>
                  ))}
                  <Td className="text-right">
                    <Amount value={r.total} strong />
                  </Td>
                </tr>
              ))}
              <tr className="font-semibold">
                <Td>Total</Td>
                {d.buckets.map((b) => (
                  <Td key={b} className="text-right">
                    <Amount value={d.totals[b]} strong />
                  </Td>
                ))}
                <Td className="text-right">
                  <Amount value={d.totals.total} strong />
                </Td>
              </tr>
            </Table>
          )
        }
      </Result>
    </>
  );
}

function Statement({ from, to }: { from: string; to: string }) {
  const [side, setSide] = useState("payable");
  const [party, setParty] = useState("");
  const [search, setSearch] = useState("");
  const suppliers = useSuppliers();
  const customers = useQuery({
    queryKey: ["/customers/", "statement", search],
    queryFn: () => api<Paginated<Customer>>("/customers/", { params: { search } }),
    enabled: side === "receivable",
  });
  type ST = { party_name: string; opening: string; closing: string; rows: { date: string; number: string; memo: string; reference: string; debit: string; credit: string; balance: string }[] };
  const q = useReport<ST>("/accounting/reports/statement/", { side, party, date_from: from, date_to: to }, Boolean(party));
  const options = side === "payable" ? (suppliers.data ?? []).map((s) => [s.id, `${s.code} ${s.name}`]) : (customers.data?.results ?? []).map((c) => [c.id, c.name]);
  return (
    <>
      <div className="mb-3 grid max-w-3xl gap-3 sm:grid-cols-3">
        <Field label="Statement for" htmlFor="st-side">
          <Select
            id="st-side"
            value={side}
            onChange={(e) => {
              setSide(e.target.value);
              setParty("");
            }}
          >
            <option value="payable">A supplier</option>
            <option value="receivable">A customer</option>
          </Select>
        </Field>
        {side === "receivable" ? (
          <Field label="Find customer" htmlFor="st-search">
            <Input id="st-search" value={search} onChange={(e) => setSearch(e.target.value)} />
          </Field>
        ) : null}
        <Field label={side === "payable" ? "Supplier" : "Customer"} htmlFor="st-party">
          <Select id="st-party" value={party} onChange={(e) => setParty(e.target.value)}>
            <option value="">Choose…</option>
            {options.map(([id, label]) => (
              <option key={id} value={id}>
                {label}
              </option>
            ))}
          </Select>
        </Field>
      </div>
      <p className="mb-3 text-sm text-muted">
        {side === "payable" ? "A positive balance is what we owe the supplier." : "A positive balance is what the customer owes us."}
      </p>
      <Result query={q}>
        {(d) => (
          <Table head={["Date", "Journal", "Memo", "Reference", "Debit", "Credit", "Balance"]}>
            <tr>
              <Td>{from}</Td>
              <Td>Opening</Td>
              <Td>{""}</Td>
              <Td>{""}</Td>
              <Td>{""}</Td>
              <Td>{""}</Td>
              <Td className="text-right">
                <Amount value={d.opening} />
              </Td>
            </tr>
            {d.rows.map((r, i) => (
              <tr key={i}>
                <Td className="whitespace-nowrap">{r.date}</Td>
                <Td className="font-mono text-xs">{r.number}</Td>
                <Td>
                  <bdi>{r.memo}</bdi>
                </Td>
                <Td className="font-mono text-xs">{r.reference}</Td>
                <Td className="text-right">
                  <Amount value={r.debit} />
                </Td>
                <Td className="text-right">
                  <Amount value={r.credit} />
                </Td>
                <Td className="text-right">
                  <Amount value={r.balance} />
                </Td>
              </tr>
            ))}
            <tr className="font-semibold">
              <Td>{to}</Td>
              <Td>Closing</Td>
              <Td>{""}</Td>
              <Td>{""}</Td>
              <Td>{""}</Td>
              <Td>{""}</Td>
              <Td className="text-right">
                <Amount value={d.closing} strong />
              </Td>
            </tr>
          </Table>
        )}
      </Result>
    </>
  );
}

function Reconciliation({ from, to }: { from: string; to: string }) {
  type INV = {
    stock_ledger_value: string;
    general_ledger_inventory: string;
    unposted_events: number;
    difference: string;
    in_transit_stock: string;
    general_ledger_in_transit: string;
    in_transit_difference: string;
    branches: { branch: string; stock_ledger: string; general_ledger: string; difference: string }[];
    reconciled: boolean;
  };
  type SRC = { rows: { name: string; source: string; ledger: string; difference: string; unposted_events: number }[]; reconciled: boolean };
  const inv = useReport<INV>("/accounting/reports/inventory-reconciliation/", {});
  const src = useReport<SRC>("/accounting/reports/source-reconciliation/", { date_from: from, date_to: to });
  return (
    <div className="space-y-6">
      <div>
        <h2 className="mb-2 text-lg font-semibold">Inventory: stock ledger against the general ledger</h2>
        <Result query={inv}>
          {(d) => (
            <>
              <p className="mb-3" data-testid="inventory-check">
                <Badge tone={d.reconciled ? "success" : "danger"}>{d.reconciled ? "Reconciled" : "Difference found"}</Badge>
                {d.unposted_events ? <span className="ms-2 text-sm text-muted">{d.unposted_events} stock event(s) not posted yet</span> : null}
              </p>
              <Table head={["Branch", "Stock ledger", "General ledger", "Difference"]}>
                {d.branches.map((b) => (
                  <tr key={b.branch}>
                    <Td>{b.branch || "No branch"}</Td>
                    <Td className="text-right">
                      <Amount value={b.stock_ledger} />
                    </Td>
                    <Td className="text-right">
                      <Amount value={b.general_ledger} />
                    </Td>
                    <Td className="text-right">
                      <Amount value={b.difference} />
                    </Td>
                  </tr>
                ))}
                <tr className="font-semibold">
                  <Td>On hand</Td>
                  <Td className="text-right">
                    <Amount value={d.stock_ledger_value} strong />
                  </Td>
                  <Td className="text-right">
                    <Amount value={d.general_ledger_inventory} strong />
                  </Td>
                  <Td className="text-right">
                    <Amount value={d.difference} strong />
                  </Td>
                </tr>
                <tr>
                  <Td>In transit</Td>
                  <Td className="text-right">
                    <Amount value={d.in_transit_stock} />
                  </Td>
                  <Td className="text-right">
                    <Amount value={d.general_ledger_in_transit} />
                  </Td>
                  <Td className="text-right">
                    <Amount value={d.in_transit_difference} />
                  </Td>
                </tr>
              </Table>
            </>
          )}
        </Result>
      </div>
      <div>
        <h2 className="mb-2 text-lg font-semibold">Operations against the ledger, {from} to {to}</h2>
        <Result query={src}>
          {(d) => (
            <>
              <p className="mb-3" data-testid="source-check">
                <Badge tone={d.reconciled ? "success" : "danger"}>{d.reconciled ? "Reconciled" : "Difference found"}</Badge>
              </p>
              <Table head={["What", "Operations", "Ledger", "Difference", "Not posted"]}>
                {d.rows.map((r) => (
                  <tr key={r.name}>
                    <Td>{r.name}</Td>
                    <Td className="text-right">
                      <Amount value={r.source} />
                    </Td>
                    <Td className="text-right">
                      <Amount value={r.ledger} />
                    </Td>
                    <Td className="text-right">
                      <Amount value={r.difference} />
                    </Td>
                    <Td className="text-right">{r.unposted_events || "—"}</Td>
                  </tr>
                ))}
              </Table>
            </>
          )}
        </Result>
      </div>
    </div>
  );
}

export default function ReportsPage() {
  const today = qatarToday();
  const [tab, setTab] = useState<Tab>("trial");
  const [from, setFrom] = useState(monthStart(today));
  const [to, setTo] = useState(today);
  const pointInTime = tab === "bs" || tab === "ageing";
  return (
    <>
      <PageHeader title="Accounting reports" description="Every figure is read from posted journal lines, so each report reconciles to the general ledger." />
      <AccountingNav />
      <div role="tablist" aria-label="Reports" className="mb-4 flex flex-wrap gap-2">
        {TABS.map(([id, label]) => (
          <button
            key={id}
            type="button"
            role="tab"
            aria-selected={tab === id}
            onClick={() => setTab(id)}
            className={`rounded-md px-3 py-1.5 text-sm ${tab === id ? "bg-navy text-white" : "bg-surface text-foreground hover:bg-background"}`}
          >
            {label}
          </button>
        ))}
      </div>
      <Card>
        <div className="mb-4 flex flex-wrap items-end gap-3">
          {pointInTime ? (
            <Field label="As of" htmlFor="rep-asof">
              <Input id="rep-asof" type="date" value={to} onChange={(e) => setTo(e.target.value)} />
            </Field>
          ) : (
            <Range from={from} to={to} setFrom={setFrom} setTo={setTo} />
          )}
        </div>
        {tab === "trial" ? <TrialBalance from={from} to={to} /> : null}
        {tab === "pl" ? <ProfitAndLoss from={from} to={to} /> : null}
        {tab === "bs" ? <BalanceSheet asOf={to} /> : null}
        {tab === "gl" ? <GeneralLedger from={from} to={to} /> : null}
        {tab === "ageing" ? <Ageing asOf={to} /> : null}
        {tab === "statement" ? <Statement from={from} to={to} /> : null}
        {tab === "recon" ? <Reconciliation from={from} to={to} /> : null}
      </Card>
    </>
  );
}
