"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import { AccountingNav, Amount } from "@/components/accounting/nav";
import { Pager, usePageInRange } from "@/components/erp/pager";
import { Badge, Button, Card, EmptyState, ErrorNotice, Field, Input, Loading, PageHeader, Select, Table, Td } from "@/components/ui";
import { checkAllocations, isAmount, useCashBank, type OpenItem } from "@/lib/accounting";
import { api, type Paginated } from "@/lib/api";
import { qatarToday } from "@/lib/delivery";
import { useSuppliers } from "@/lib/inventory";
import { canOrganizationWide } from "@/lib/permissions";
import { useMe } from "@/lib/session";
import type { Customer } from "@/lib/types";
import { useUrlPage, useUrlState } from "@/lib/url-state";

type Direction = "supplier_payment" | "customer_receipt";

type Payment = {
  id: string;
  number: string;
  direction: Direction;
  party_name: string;
  date: string;
  cash_bank_name: string;
  amount: string;
  unallocated: string;
  allocations: { reference: string; amount: string }[];
  reference: string;
  status: "posted" | "voided";
  journal: string | null;
  void_reason: string;
};

function PartyPicker({ direction, value, onChange }: { direction: Direction; value: string; onChange: (id: string) => void }) {
  const suppliers = useSuppliers();
  const [search, setSearch] = useState("");
  const customers = useQuery({
    queryKey: ["/customers/", "pay", search],
    queryFn: () => api<Paginated<Customer>>("/customers/", { params: { search, is_active: "true" } }),
    enabled: direction === "customer_receipt",
  });
  if (direction === "supplier_payment") {
    return (
      <Field label="Supplier" htmlFor="pay-party">
        <Select id="pay-party" value={value} onChange={(e) => onChange(e.target.value)} required>
          <option value="">Choose…</option>
          {(suppliers.data ?? []).map((s) => (
            <option key={s.id} value={s.id}>
              {s.code} {s.name}
            </option>
          ))}
        </Select>
      </Field>
    );
  }
  return (
    <div className="grid gap-2 sm:grid-cols-2">
      <Field label="Find customer" htmlFor="pay-search">
        <Input id="pay-search" value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Name or phone" />
      </Field>
      <Field label="Customer" htmlFor="pay-party">
        <Select id="pay-party" value={value} onChange={(e) => onChange(e.target.value)} required>
          <option value="">Choose…</option>
          {(customers.data?.results ?? []).map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </Select>
      </Field>
    </div>
  );
}

function NewPayment({ direction, onDone }: { direction: Direction; onDone: () => void }) {
  const cashBank = useCashBank();
  const [party, setParty] = useState("");
  const [v, setV] = useState({ date: qatarToday(), cash_bank: "", amount: "", reference: "", note: "" });
  const [alloc, setAlloc] = useState<Record<string, string>>({});
  const side = direction === "supplier_payment" ? "payable" : "receivable";
  const items = useQuery({
    queryKey: ["/accounting/open-items/", side, party],
    queryFn: () => api<{ items: OpenItem[] }>("/accounting/open-items/", { params: { side, party } }),
    enabled: Boolean(party),
  });
  // Positive balances only (isAmount rejects negatives); credits stay on the account.
  const owed = (items.data?.items ?? []).filter((i) => isAmount(i.balance));
  const rows = owed.map((i) => ({ reference: i.reference, amount: alloc[i.reference] ?? "", balance: i.balance }));
  const problems = checkAllocations(v.amount, rows);
  const save = useMutation({
    mutationFn: () =>
      api("/accounting/payments/", {
        method: "POST",
        body: {
          ...v,
          direction,
          [direction === "supplier_payment" ? "supplier" : "customer"]: party,
          allocations: rows.filter((r) => r.amount.trim()).map((r) => ({ reference: r.reference, amount: r.amount })),
        },
      }),
    onSuccess: onDone,
  });
  return (
    <form
      className="mb-4 space-y-3 rounded-md border border-border p-3"
      onSubmit={(e) => {
        e.preventDefault();
        if (!problems.length) save.mutate();
      }}
    >
      {save.error ? <ErrorNotice error={save.error} /> : null}
      <PartyPicker
        direction={direction}
        value={party}
        onChange={(id) => {
          setParty(id);
          setAlloc({});
        }}
      />
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Field label="Date" htmlFor="pay-date">
          <Input id="pay-date" type="date" value={v.date} onChange={(e) => setV({ ...v, date: e.target.value })} required />
        </Field>
        <Field label={direction === "supplier_payment" ? "Paid from" : "Received into"} htmlFor="pay-cash">
          <Select id="pay-cash" value={v.cash_bank} onChange={(e) => setV({ ...v, cash_bank: e.target.value })} required>
            <option value="">Choose…</option>
            {(cashBank.data ?? []).filter((c) => c.is_active).map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Amount (QAR)" htmlFor="pay-amount" error={v.amount && !isAmount(v.amount) ? "Enter an amount" : undefined}>
          <Input id="pay-amount" inputMode="decimal" value={v.amount} onChange={(e) => setV({ ...v, amount: e.target.value })} required />
        </Field>
        <Field label="Reference" htmlFor="pay-ref">
          <Input id="pay-ref" value={v.reference} onChange={(e) => setV({ ...v, reference: e.target.value })} placeholder="Cheque or transfer no." />
        </Field>
      </div>
      {party ? (
        items.isPending ? (
          <Loading />
        ) : owed.length === 0 ? (
          <p className="text-sm text-muted">Nothing is open for this {direction === "supplier_payment" ? "supplier" : "customer"}. The whole amount stays unallocated.</p>
        ) : (
          <Table head={["Document", "Date", "Due", "Balance", "Settle now"]}>
            {owed.map((i) => (
              <tr key={i.reference}>
                <Td className="font-mono text-xs">{i.reference || "—"}</Td>
                <Td>{i.date}</Td>
                <Td>{i.due_date ?? "—"}</Td>
                <Td className="text-right">
                  <Amount value={i.balance} />
                </Td>
                <Td>
                  <span className="flex gap-2">
                    <Input
                      aria-label={`Settle ${i.reference}`}
                      inputMode="decimal"
                      className="w-28"
                      value={alloc[i.reference] ?? ""}
                      onChange={(e) => setAlloc({ ...alloc, [i.reference]: e.target.value })}
                    />
                    <button type="button" className="text-xs text-blue hover:underline" onClick={() => setAlloc({ ...alloc, [i.reference]: i.balance })}>
                      All
                    </button>
                  </span>
                </Td>
              </tr>
            ))}
          </Table>
        )
      ) : null}
      {problems.length ? (
        <ul className="list-disc ps-5 text-sm text-danger">
          {problems.map((p) => (
            <li key={p}>{p}</li>
          ))}
        </ul>
      ) : null}
      <span className="flex gap-2">
        <Button type="submit" disabled={save.isPending || problems.length > 0}>
          {direction === "supplier_payment" ? "Record payment" : "Record receipt"}
        </Button>
        <Button type="button" variant="secondary" onClick={onDone}>
          Back
        </Button>
      </span>
    </form>
  );
}

export default function PaymentsPage() {
  const { data: me } = useMe();
  const client = useQueryClient();
  const [adding, setAdding] = useState<Direction | null>(null);
  const [filter, setFilter] = useUrlState("direction");
  const [page, setPage] = useUrlPage();
  const [voiding, setVoiding] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const payments = useQuery({ placeholderData: keepPreviousData,
    queryKey: ["/accounting/payments/", filter, page],
    queryFn: () => api<Paginated<Payment>>("/accounting/payments/", { params: { direction: filter, page: String(page) } }),
  });
  usePageInRange(payments, page, setPage);
  const refresh = () => {
    void client.invalidateQueries({ queryKey: ["/accounting/payments/"] });
    void client.invalidateQueries({ queryKey: ["/accounting/open-items/"] });
  };
  const voidIt = useMutation({
    mutationFn: () => api(`/accounting/payments/${voiding}/void/`, { method: "POST", body: { reason } }),
    onSuccess: () => {
      setVoiding(null);
      setReason("");
      refresh();
    },
  });
  const canPay = canOrganizationWide(me, "accounting.record_payment");
  return (
    <>
      <PageHeader
        title="Payments and receipts"
        description="Pay suppliers and receive from customers against their open documents. What is not allocated stays on the account as a credit."
      />
      <AccountingNav />
      <Card
        actions={
          canPay && !adding ? (
            <span className="flex gap-2">
              <Button variant="secondary" onClick={() => setAdding("supplier_payment")}>
                Pay supplier
              </Button>
              <Button variant="secondary" onClick={() => setAdding("customer_receipt")}>
                Receive from customer
              </Button>
            </span>
          ) : null
        }
      >
        {adding ? (
          <NewPayment
            key={adding}
            direction={adding}
            onDone={() => {
              setAdding(null);
              refresh();
            }}
          />
        ) : null}
        <div className="mb-3 max-w-xs">
          <Field label="Show" htmlFor="pay-filter">
            <Select
              id="pay-filter"
              value={filter}
              onChange={(e) => {
                setFilter(e.target.value);
                setPage(1);
              }}
            >
              <option value="">Everything</option>
              <option value="supplier_payment">Supplier payments</option>
              <option value="customer_receipt">Customer receipts</option>
            </Select>
          </Field>
        </div>
        {voidIt.error ? <ErrorNotice error={voidIt.error} /> : null}
        {!payments.data ? (
          <Loading />
        ) : payments.data.results.length === 0 ? (
          <EmptyState>No payments yet.</EmptyState>
        ) : (
          <>
            <Table stale={payments.isPlaceholderData} head={["Number", "Date", "Party", "Account", "Amount", "Unallocated", "Settles", "Status", ""]}>
              {payments.data.results.map((p) => (
                <tr key={p.id}>
                  <Td className="font-mono text-xs">
                    {p.journal ? (
                      <Link className="text-blue hover:underline" href={`/erp/accounting/journals/${p.journal}`}>
                        {p.number}
                      </Link>
                    ) : (
                      p.number
                    )}
                  </Td>
                  <Td className="whitespace-nowrap">{p.date}</Td>
                  <Td>
                    <bdi>{p.party_name}</bdi>
                    <span className="block text-xs text-muted">{p.direction === "supplier_payment" ? "Paid" : "Received"}</span>
                  </Td>
                  <Td>{p.cash_bank_name}</Td>
                  <Td className="text-right">
                    <Amount value={p.amount} />
                  </Td>
                  <Td className="text-right">
                    <Amount value={p.unallocated} />
                  </Td>
                  <Td className="text-xs">{p.allocations.map((a) => `${a.reference} ${a.amount}`).join(", ") || "—"}</Td>
                  <Td>
                    <Badge tone={p.status === "posted" ? "success" : "danger"}>{p.status}</Badge>
                    {p.void_reason ? <span className="block text-xs text-danger">{p.void_reason}</span> : null}
                  </Td>
                  <Td>
                    {canPay && p.status === "posted" ? (
                      voiding === p.id ? (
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
                        <button type="button" className="text-sm text-danger hover:underline" onClick={() => setVoiding(p.id)}>
                          Void
                        </button>
                      )
                    ) : null}
                  </Td>
                </tr>
              ))}
            </Table>
            <Pager page={page} count={payments.data.count} onChange={setPage} />
          </>
        )}
      </Card>
    </>
  );
}
