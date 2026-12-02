"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";

import { BackLink, Facts } from "@/components/inventory/parts";
import { CreditFigures } from "@/components/orders/parts";
import { Badge, Button, Card, EmptyState, ErrorNotice, Field, Input, Loading, PageHeader, Select, Table, Td } from "@/components/ui";
import { api, type Paginated } from "@/lib/api";
import { formatPrice, isDecimal } from "@/lib/decimal";
import { ageing, COMMUNICATION_KINDS, type Credit } from "@/lib/orders";
import { canAnywhere, canOrganizationWide, formatDateTime } from "@/lib/permissions";
import { useMe } from "@/lib/session";
import type { Customer } from "@/lib/types";

type Contact = { id: string; customer: string; name: string; position: string; phone: string; email: string; is_primary: boolean; is_active: boolean };
type Address = { id: string; customer: string; label: string; kind: string; line1: string; area: string; text: string; is_default: boolean; is_active: boolean };
type Change = { id: string; created_at: string; credit_limit_before: string; credit_limit_after: string; terms_before: number; terms_after: number; hold_before: boolean; hold_after: boolean; reason: string; changed_by_name: string };
type Override = { id: string; at: string; reason: string; order: string; order_amount: string; exposure: string; credit_limit: string; on_hold: boolean; approved_by: string };
type CreditDetail = Credit & { changes: Change[]; overrides: Override[] };
type Communication = { id: string; kind: string; outgoing: boolean; subject: string; body: string; occurred_at: string; follow_up_on: string | null; automatic: boolean; recorded_by_name: string; contact_name: string };
type StatementRow = { date: string; number: string; reference: string; description: string; debit: string; credit: string; balance: string };
type Statement = { date_from: string; date_to: string; opening: string; closing: string; rows: StatementRow[]; open_items: { reference: string; date: string; due_date: string | null; balance: string; days_overdue: number }[] };
type HistoryRow = { kind: string; id: string; number: string; date: string; branch: string; total: string; status: string; status_label: string };

const TABS = ["Account", "Contacts", "Statement", "History", "Communications"] as const;
const HISTORY: Record<string, [string, string | null]> = {
  pos_sale: ["Till sale", "/erp/sales"],
  online_order: ["Online order", "/erp/online-orders"],
  quotation: ["Quotation", "/erp/quotations"],
  sales_order: ["Sales order", "/erp/sales-orders"],
  sales_invoice: ["Invoice", "/erp/sales-invoices"],
};

export default function CustomerPage() {
  const { id } = useParams<{ id: string }>();
  const [tab, setTab] = useState<(typeof TABS)[number]>("Account");
  const customer = useQuery({ queryKey: ["customers", id], queryFn: () => api<Customer>(`/customers/${id}/`) });
  if (customer.isPending) return <Loading />;
  if (customer.error) return <ErrorNotice error={customer.error} />;
  const c = customer.data;
  return (
    <>
      <BackLink href="/erp/customers">Customers</BackLink>
      <PageHeader
        title={c.name}
        description={`${c.code} · ${c.customer_type}${c.group_name ? ` · ${c.group_name}` : ""} · ${c.effective_price_type} prices`}
        actions={c.credit_hold ? <Badge tone="danger">On credit hold</Badge> : null}
      />
      <Facts
        items={[
          ["Phone", c.phone || null],
          ["Email", c.email || null],
          ["Commercial registration", c.commercial_registration || null],
          ["Tax number", c.tax_number || null],
        ]}
      />
      {c.notes ? <p className="mb-4 text-sm text-muted">{c.notes}</p> : null}
      <div role="tablist" className="mb-4 flex flex-wrap gap-2">
        {TABS.map((t) => (
          <Button key={t} role="tab" aria-selected={tab === t} variant={tab === t ? "primary" : "secondary"} onClick={() => setTab(t)}>
            {t}
          </Button>
        ))}
      </div>
      {tab === "Account" ? <Account customer={c} /> : null}
      {tab === "Contacts" ? <Contacts customer={c} /> : null}
      {tab === "Statement" ? <StatementView customer={c} /> : null}
      {tab === "History" ? <History customer={c} /> : null}
      {tab === "Communications" ? <Communications customer={c} /> : null}
    </>
  );
}

function Account({ customer }: { customer: Customer }) {
  const { data: me } = useMe();
  const client = useQueryClient();
  const credit = useQuery({ queryKey: ["customers", customer.id, "credit"], queryFn: () => api<CreditDetail>(`/customers/${customer.id}/credit/`) });
  const prices = useQuery({
    queryKey: ["customers", customer.id, "price-lists"],
    queryFn: () => api<{ price_type: string; group: string | null; lists: { id: string; code: string; name: string; kind: string; is_active: boolean; valid_from: string | null; valid_to: string | null }[] }>(`/customers/${customer.id}/price-lists/`),
  });
  const [form, setForm] = useState({ credit_limit: "", payment_terms_days: "", hold: "", hold_reason: "", reason: "" });
  const save = useMutation({
    mutationFn: () =>
      api<Customer>(`/customers/${customer.id}/set-credit/`, {
        method: "POST",
        body: {
          reason: form.reason,
          ...(form.credit_limit ? { credit_limit: form.credit_limit } : {}),
          ...(form.payment_terms_days ? { payment_terms_days: Number(form.payment_terms_days) } : {}),
          ...(form.hold ? { credit_hold: form.hold === "hold", hold_reason: form.hold_reason } : {}),
        },
      }),
    onSuccess: (c) => {
      client.setQueryData(["customers", customer.id], c);
      client.invalidateQueries({ queryKey: ["customers", customer.id, "credit"] });
      setForm({ credit_limit: "", payment_terms_days: "", hold: "", hold_reason: "", reason: "" });
    },
  });
  const canSet = canOrganizationWide(me, "customers.credit");
  const valid = form.reason.trim() && (!form.credit_limit || isDecimal(form.credit_limit, 2)) && (!form.payment_terms_days || /^\d+$/.test(form.payment_terms_days)) && (form.credit_limit || form.payment_terms_days || form.hold);
  const set = (key: keyof typeof form) => (e: { target: { value: string } }) => setForm((f) => ({ ...f, [key]: e.target.value }));

  return (
    <div className="grid gap-6">
      <Card title="Credit">
        {credit.isPending ? (
          <Loading />
        ) : credit.error ? (
          <ErrorNotice error={credit.error} />
        ) : (
          <>
            <CreditFigures credit={credit.data} />
            <p className="mt-3 text-sm text-muted">
              Exposure is the posted balance {formatPrice(credit.data.receivable)}, plus invoices still posting {formatPrice(credit.data.unposted_invoices)}, plus confirmed orders not yet
              invoiced {formatPrice(credit.data.open_orders)}. Payment terms: {credit.data.payment_terms_days} days.
            </p>
          </>
        )}
      </Card>
      {canSet ? (
        <Card title="Change credit">
          <form
            className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5 lg:items-end"
            onSubmit={(e) => {
              e.preventDefault();
              if (valid) save.mutate();
            }}
          >
            <Field label="New credit limit" htmlFor="credit-limit">
              <Input id="credit-limit" inputMode="decimal" value={form.credit_limit} onChange={set("credit_limit")} />
            </Field>
            <Field label="Payment terms (days)" htmlFor="credit-terms">
              <Input id="credit-terms" inputMode="numeric" value={form.payment_terms_days} onChange={set("payment_terms_days")} />
            </Field>
            <Field label="Credit hold" htmlFor="credit-hold">
              <Select id="credit-hold" value={form.hold} onChange={set("hold")}>
                <option value="">No change</option>
                <option value="hold">Put on hold</option>
                <option value="release">Release hold</option>
              </Select>
            </Field>
            <Field label="Reason" htmlFor="credit-reason">
              <Input id="credit-reason" value={form.reason} onChange={set("reason")} />
            </Field>
            <Button type="submit" disabled={!valid || save.isPending}>
              Save credit
            </Button>
            <div className="sm:col-span-2 lg:col-span-5">
              <ErrorNotice error={save.error} />
            </div>
          </form>
        </Card>
      ) : null}
      {credit.data?.changes.length ? (
        <Card title="Credit changes">
          <Table head={["When", "Limit", "Terms", "Hold", "Reason", "By"]}>
            {credit.data.changes.map((ch) => (
              <tr key={ch.id}>
                <Td className="whitespace-nowrap text-xs">{formatDateTime(ch.created_at)}</Td>
                <Td>
                  {formatPrice(ch.credit_limit_before)} → {formatPrice(ch.credit_limit_after)}
                </Td>
                <Td>
                  {ch.terms_before} → {ch.terms_after}
                </Td>
                <Td>{ch.hold_before === ch.hold_after ? (ch.hold_after ? "On hold" : "—") : ch.hold_after ? "Put on hold" : "Released"}</Td>
                <Td>{ch.reason}</Td>
                <Td>{ch.changed_by_name}</Td>
              </tr>
            ))}
          </Table>
        </Card>
      ) : null}
      {credit.data?.overrides.length ? (
        <Card title="Credit overrides">
          <Table head={["When", "Order", "Amount", "Exposure before", "Limit", "Reason", "Approved by"]}>
            {credit.data.overrides.map((o) => (
              <tr key={o.id}>
                <Td className="whitespace-nowrap text-xs">{formatDateTime(o.at)}</Td>
                <Td className="font-mono text-xs">{o.order || "—"}</Td>
                <Td>{formatPrice(o.order_amount)}</Td>
                <Td>{formatPrice(o.exposure)}</Td>
                <Td>{o.on_hold ? "On hold" : formatPrice(o.credit_limit)}</Td>
                <Td>{o.reason}</Td>
                <Td>{o.approved_by}</Td>
              </tr>
            ))}
          </Table>
        </Card>
      ) : null}
      <Card title="Price lists">
        {prices.isPending ? (
          <Loading />
        ) : prices.error ? (
          <ErrorNotice error={prices.error} />
        ) : (
          <>
            <p className="mb-3 text-sm">
              Sells at <Badge tone="info">{prices.data.price_type}</Badge> prices{prices.data.group ? ` through the group ${prices.data.group}` : ""}.
            </p>
            {prices.data.lists.length === 0 ? (
              <EmptyState>No price lists assigned to this customer or their group.</EmptyState>
            ) : (
              <ul className="divide-y divide-border text-sm">
                {prices.data.lists.map((l) => (
                  <li key={l.id} className="flex justify-between py-2">
                    <Link className="text-blue hover:underline" href={`/erp/price-lists/${l.id}`}>
                      <span className="font-mono text-xs">{l.code}</span> {l.name}
                    </Link>
                    <span className="text-xs text-muted">
                      {l.is_active ? "" : "Archived · "}
                      {l.valid_from || l.valid_to ? `${l.valid_from ?? "…"} to ${l.valid_to ?? "…"}` : "Always"}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </>
        )}
      </Card>
    </div>
  );
}

function Contacts({ customer }: { customer: Customer }) {
  const { data: me } = useMe();
  const client = useQueryClient();
  const canManage = canAnywhere(me, "customers.manage");
  const contacts = useQuery({ queryKey: ["customer-contacts", customer.id, "all"], queryFn: () => api<Contact[]>("/customer-contacts/", { params: { customer: customer.id } }) });
  const addresses = useQuery({ queryKey: ["customer-addresses", customer.id, "all"], queryFn: () => api<Address[]>("/customer-addresses/", { params: { customer: customer.id } }) });
  const [contact, setContact] = useState({ name: "", position: "", phone: "", email: "", is_primary: false });
  const [address, setAddress] = useState({ label: "", kind: "delivery", line1: "", area: "", is_default: false });
  const refresh = () => {
    client.invalidateQueries({ queryKey: ["customer-contacts", customer.id] });
    client.invalidateQueries({ queryKey: ["customer-addresses", customer.id] });
  };
  const addContact = useMutation({
    mutationFn: () => api("/customer-contacts/", { method: "POST", body: { ...contact, customer: customer.id } }),
    onSuccess: () => {
      setContact({ name: "", position: "", phone: "", email: "", is_primary: false });
      refresh();
    },
  });
  const addAddress = useMutation({
    mutationFn: () => api("/customer-addresses/", { method: "POST", body: { ...address, customer: customer.id } }),
    onSuccess: () => {
      setAddress({ label: "", kind: "delivery", line1: "", area: "", is_default: false });
      refresh();
    },
  });
  return (
    <div className="grid gap-6 xl:grid-cols-2">
      <Card title="Contacts">
        {contacts.isPending ? (
          <Loading />
        ) : contacts.error ? (
          <ErrorNotice error={contacts.error} />
        ) : contacts.data.length === 0 ? (
          <EmptyState>No contacts yet.</EmptyState>
        ) : (
          <ul className="divide-y divide-border text-sm" aria-label="Contacts">
            {contacts.data.map((p) => (
              <li key={p.id} className="py-2">
                <span className="font-medium">{p.name}</span> {p.is_primary ? <Badge tone="success">Primary</Badge> : null} {p.is_active ? null : <Badge>Archived</Badge>}
                <span className="block text-xs text-muted">{[p.position, p.phone, p.email].filter(Boolean).join(" · ")}</span>
              </li>
            ))}
          </ul>
        )}
        {canManage ? (
          <form
            className="mt-4 grid gap-2 sm:grid-cols-2"
            onSubmit={(e) => {
              e.preventDefault();
              if (contact.name.trim()) addContact.mutate();
            }}
          >
            <Input aria-label="Contact name" placeholder="Name" value={contact.name} onChange={(e) => setContact((f) => ({ ...f, name: e.target.value }))} />
            <Input aria-label="Contact position" placeholder="Position" value={contact.position} onChange={(e) => setContact((f) => ({ ...f, position: e.target.value }))} />
            <Input aria-label="Contact phone" placeholder="Phone" type="tel" value={contact.phone} onChange={(e) => setContact((f) => ({ ...f, phone: e.target.value }))} />
            <Input aria-label="Contact email" placeholder="Email" type="email" value={contact.email} onChange={(e) => setContact((f) => ({ ...f, email: e.target.value }))} />
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={contact.is_primary} onChange={(e) => setContact((f) => ({ ...f, is_primary: e.target.checked }))} /> Primary contact
            </label>
            <Button type="submit" variant="secondary" disabled={!contact.name.trim() || addContact.isPending}>
              Add contact
            </Button>
            <div className="sm:col-span-2">
              <ErrorNotice error={addContact.error} />
            </div>
          </form>
        ) : null}
      </Card>
      <Card title="Addresses">
        {addresses.isPending ? (
          <Loading />
        ) : addresses.error ? (
          <ErrorNotice error={addresses.error} />
        ) : addresses.data.length === 0 ? (
          <EmptyState>No addresses yet.</EmptyState>
        ) : (
          <ul className="divide-y divide-border text-sm" aria-label="Addresses">
            {addresses.data.map((a) => (
              <li key={a.id} className="py-2">
                <span className="font-medium">{a.label}</span> <Badge tone="info">{a.kind}</Badge> {a.is_default ? <Badge tone="success">Default</Badge> : null} {a.is_active ? null : <Badge>Archived</Badge>}
                <span className="block text-xs text-muted">{a.text}</span>
              </li>
            ))}
          </ul>
        )}
        {canManage ? (
          <form
            className="mt-4 grid gap-2 sm:grid-cols-2"
            onSubmit={(e) => {
              e.preventDefault();
              if (address.label.trim() && address.line1.trim()) addAddress.mutate();
            }}
          >
            <Input aria-label="Address label" placeholder="Label, e.g. Lusail site" value={address.label} onChange={(e) => setAddress((f) => ({ ...f, label: e.target.value }))} />
            <Select aria-label="Address kind" value={address.kind} onChange={(e) => setAddress((f) => ({ ...f, kind: e.target.value }))}>
              <option value="billing">Billing</option>
              <option value="delivery">Delivery</option>
              <option value="site">Project site</option>
            </Select>
            <Input aria-label="Address line" placeholder="Street, building or plot" value={address.line1} onChange={(e) => setAddress((f) => ({ ...f, line1: e.target.value }))} />
            <Input aria-label="Address area" placeholder="Area" value={address.area} onChange={(e) => setAddress((f) => ({ ...f, area: e.target.value }))} />
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={address.is_default} onChange={(e) => setAddress((f) => ({ ...f, is_default: e.target.checked }))} /> Default address
            </label>
            <Button type="submit" variant="secondary" disabled={!address.label.trim() || !address.line1.trim() || addAddress.isPending}>
              Add address
            </Button>
            <div className="sm:col-span-2">
              <ErrorNotice error={addAddress.error} />
            </div>
          </form>
        ) : null}
      </Card>
    </div>
  );
}

function StatementView({ customer }: { customer: Customer }) {
  const [range, setRange] = useState({ date_from: "", date_to: "" });
  const statement = useQuery({
    queryKey: ["customers", customer.id, "statement", range],
    queryFn: () => api<Statement>(`/customers/${customer.id}/statement/`, { params: range }),
  });
  return (
    <div className="grid gap-6">
      <Card title="Statement">
        <div className="mb-4 flex flex-wrap items-end gap-3">
          <Field label="From" htmlFor="st-from">
            <Input id="st-from" type="date" value={range.date_from} onChange={(e) => setRange((r) => ({ ...r, date_from: e.target.value }))} />
          </Field>
          <Field label="To" htmlFor="st-to">
            <Input id="st-to" type="date" value={range.date_to} onChange={(e) => setRange((r) => ({ ...r, date_to: e.target.value }))} />
          </Field>
        </div>
        {statement.isPending ? (
          <Loading />
        ) : statement.error ? (
          <ErrorNotice error={statement.error} />
        ) : (
          <>
            <p className="mb-2 text-sm">
              {statement.data.date_from} to {statement.data.date_to}. Opening balance <span className="font-medium">{formatPrice(statement.data.opening)}</span>, closing balance{" "}
              <span className="font-medium" data-testid="statement-closing">
                {formatPrice(statement.data.closing)}
              </span>
              .
            </p>
            {statement.data.rows.length === 0 ? (
              <EmptyState>No movements in this period.</EmptyState>
            ) : (
              <Table head={["Date", "Entry", "Reference", "Description", "Debit", "Credit", "Balance"]}>
                {statement.data.rows.map((r, i) => (
                  <tr key={`${r.number}-${i}`}>
                    <Td className="whitespace-nowrap">{r.date}</Td>
                    <Td className="font-mono text-xs">{r.number}</Td>
                    <Td className="font-mono text-xs">{r.reference}</Td>
                    <Td>{r.description}</Td>
                    <Td>{Number(r.debit) ? formatPrice(r.debit) : ""}</Td>
                    <Td>{Number(r.credit) ? formatPrice(r.credit) : ""}</Td>
                    <Td className="font-medium">{formatPrice(r.balance)}</Td>
                  </tr>
                ))}
              </Table>
            )}
          </>
        )}
      </Card>
      {statement.data ? (
        <Card title="Open invoices and ageing">
          <div className="mb-4 grid gap-2 text-sm sm:grid-cols-5">
            {ageing(statement.data.open_items).map((b) => (
              <div key={b.label} className="rounded-md border border-border p-2">
                <div className="text-xs text-muted">{b.label}</div>
                <div className="font-semibold">{b.amount}</div>
              </div>
            ))}
          </div>
          {statement.data.open_items.length === 0 ? (
            <EmptyState>Nothing open.</EmptyState>
          ) : (
            <Table head={["Reference", "Date", "Due", "Days overdue", "Balance"]}>
              {statement.data.open_items.map((i) => (
                <tr key={i.reference}>
                  <Td className="font-mono text-xs">{i.reference}</Td>
                  <Td>{i.date}</Td>
                  <Td>{i.due_date ?? "—"}</Td>
                  <Td>{i.days_overdue ? <Badge tone="danger">{i.days_overdue}</Badge> : "—"}</Td>
                  <Td>{formatPrice(i.balance)}</Td>
                </tr>
              ))}
            </Table>
          )}
        </Card>
      ) : null}
    </div>
  );
}

function History({ customer }: { customer: Customer }) {
  const history = useQuery({ queryKey: ["customers", customer.id, "history"], queryFn: () => api<{ rows: HistoryRow[] }>(`/customers/${customer.id}/history/`) });
  return (
    <Card title="Purchase history">
      {history.isPending ? (
        <Loading />
      ) : history.error ? (
        <ErrorNotice error={history.error} />
      ) : history.data.rows.length === 0 ? (
        <EmptyState>No purchases in the branches you can see.</EmptyState>
      ) : (
        <Table head={["Date", "Document", "Number", "Branch", "Status", "Total"]}>
          {history.data.rows.map((r) => {
            const [label, base] = HISTORY[r.kind] ?? [r.kind, null];
            return (
              <tr key={`${r.kind}-${r.id}`}>
                <Td className="whitespace-nowrap">{r.date}</Td>
                <Td>{label}</Td>
                <Td className="font-mono text-xs">
                  {base ? (
                    <Link className="text-blue hover:underline" href={`${base}/${r.id}`}>
                      {r.number}
                    </Link>
                  ) : (
                    r.number
                  )}
                </Td>
                <Td className="font-mono text-xs">{r.branch}</Td>
                <Td>{r.status_label}</Td>
                <Td>{formatPrice(r.total)}</Td>
              </tr>
            );
          })}
        </Table>
      )}
    </Card>
  );
}

function Communications({ customer }: { customer: Customer }) {
  const { data: me } = useMe();
  const client = useQueryClient();
  const canManage = canAnywhere(me, "customers.manage");
  const log = useQuery({
    queryKey: ["customer-communications", customer.id],
    queryFn: () => api<Paginated<Communication>>("/customer-communications/", { params: { customer: customer.id } }),
  });
  const [form, setForm] = useState({ kind: "call", subject: "", body: "", follow_up_on: "" });
  const add = useMutation({
    mutationFn: () =>
      api("/customer-communications/", {
        method: "POST",
        body: { ...form, customer: customer.id, occurred_at: new Date().toISOString(), follow_up_on: form.follow_up_on || null },
      }),
    onSuccess: () => {
      setForm({ kind: "call", subject: "", body: "", follow_up_on: "" });
      client.invalidateQueries({ queryKey: ["customer-communications", customer.id] });
    },
  });
  const remind = useMutation({
    mutationFn: () => api<{ sent: boolean; detail?: string }>(`/customers/${customer.id}/send-reminder/`, { method: "POST" }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["customer-communications", customer.id] }),
  });
  return (
    <div className="grid gap-6">
      {canManage ? (
        <Card
          title="Log a conversation"
          actions={
            <Button variant="secondary" disabled={remind.isPending} onClick={() => remind.mutate()}>
              Send payment reminder
            </Button>
          }
        >
          {remind.data ? (
            <p className="mb-3 text-sm" role="status">
              {remind.data.sent ? (customer.email ? `Reminder emailed to ${customer.email}.` : "No email address: the reminder is logged for a phone call.") : remind.data.detail}
            </p>
          ) : null}
          <ErrorNotice error={remind.error} />
          <form
            className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4 lg:items-end"
            onSubmit={(e) => {
              e.preventDefault();
              if (form.subject.trim()) add.mutate();
            }}
          >
            <Field label="Kind" htmlFor="comm-kind">
              <Select id="comm-kind" value={form.kind} onChange={(e) => setForm((f) => ({ ...f, kind: e.target.value }))}>
                {COMMUNICATION_KINDS.map(([v, l]) => (
                  <option key={v} value={v}>
                    {l}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Subject" htmlFor="comm-subject">
              <Input id="comm-subject" value={form.subject} onChange={(e) => setForm((f) => ({ ...f, subject: e.target.value }))} />
            </Field>
            <Field label="Follow up on" htmlFor="comm-follow">
              <Input id="comm-follow" type="date" value={form.follow_up_on} onChange={(e) => setForm((f) => ({ ...f, follow_up_on: e.target.value }))} />
            </Field>
            <Button type="submit" disabled={!form.subject.trim() || add.isPending}>
              Log it
            </Button>
            <div className="sm:col-span-2 lg:col-span-4">
              <Field label="Details" htmlFor="comm-body">
                <Input id="comm-body" value={form.body} onChange={(e) => setForm((f) => ({ ...f, body: e.target.value }))} />
              </Field>
            </div>
            <div className="sm:col-span-2 lg:col-span-4">
              <ErrorNotice error={add.error} />
            </div>
          </form>
        </Card>
      ) : null}
      <Card title="Communication history">
        {log.isPending ? (
          <Loading />
        ) : log.error ? (
          <ErrorNotice error={log.error} />
        ) : log.data.results.length === 0 ? (
          <EmptyState>Nothing logged yet.</EmptyState>
        ) : (
          <ul className="divide-y divide-border text-sm" aria-label="Communication history">
            {log.data.results.map((m) => (
              <li key={m.id} className="py-2">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge tone={m.kind === "reminder" ? "danger" : "info"}>{m.kind}</Badge>
                  <span className="font-medium">{m.subject}</span>
                  <span className="text-xs text-muted">
                    {formatDateTime(m.occurred_at)} · {m.automatic ? "Automatic" : m.recorded_by_name}
                    {m.follow_up_on ? ` · follow up ${m.follow_up_on}` : ""}
                  </span>
                </div>
                {m.body ? <p className="mt-1 whitespace-pre-line text-xs text-muted">{m.body}</p> : null}
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
