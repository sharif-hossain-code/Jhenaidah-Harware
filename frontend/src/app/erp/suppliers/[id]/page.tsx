"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useParams } from "next/navigation";
import { useState } from "react";

import { BackLink } from "@/components/inventory/parts";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorNotice,
  Field,
  Input,
  Loading,
  PageHeader,
  Table,
  Td,
} from "@/components/ui";
import { api, type Paginated } from "@/lib/api";
import { canOrganizationWide } from "@/lib/permissions";
import { useMe } from "@/lib/session";
import type { Supplier, SupplierContact } from "@/lib/types";

const PROFILE_FIELDS: [keyof Supplier, string, string][] = [
  ["phone", "Phone", "tel"],
  ["email", "Email", "email"],
  ["tax_number", "Tax or CR number", "text"],
  ["payment_terms_days", "Payment terms (days)", "number"],
  ["address", "Address", "text"],
  ["notes", "Notes", "text"],
];

export default function SupplierPage() {
  const { id } = useParams<{ id: string }>();
  const { data: me } = useMe();
  const client = useQueryClient();
  const canManage = canOrganizationWide(me, "suppliers.manage");
  const supplier = useQuery({
    queryKey: ["suppliers", id],
    queryFn: () => api<Supplier>(`/suppliers/${id}/`),
  });
  if (supplier.isPending) return <Loading />;
  if (supplier.error) return <ErrorNotice error={supplier.error} />;
  const s = supplier.data;
  return (
    <>
      <BackLink href="/erp/suppliers">Suppliers</BackLink>
      <PageHeader
        title={`${s.code} · ${s.name}`}
        description={`Currency ${s.currency}`}
        actions={
          s.is_active ? (
            <Badge tone="success">Active</Badge>
          ) : (
            <Badge>Archived</Badge>
          )
        }
      />
      <div className="grid gap-6 xl:grid-cols-2">
        <div className="min-w-0">
          <Profile
            key={JSON.stringify(s)}
            supplier={s}
            canManage={canManage}
            onSaved={(saved) => {
              client.setQueryData(["suppliers", id], saved);
              client.invalidateQueries({ queryKey: ["suppliers"] });
            }}
          />
        </div>
        <div className="min-w-0">
          <Contacts supplierId={id} canManage={canManage} />
        </div>
      </div>
    </>
  );
}

function Profile({
  supplier,
  canManage,
  onSaved,
}: {
  supplier: Supplier;
  canManage: boolean;
  onSaved: (s: Supplier) => void;
}) {
  const [form, setForm] = useState<Record<string, string>>(() =>
    Object.fromEntries(
      PROFILE_FIELDS.map(([k]) => [k, String(supplier[k] ?? "")]),
    ),
  );
  const save = useMutation({
    mutationFn: () =>
      api<Supplier>(`/suppliers/${supplier.id}/`, {
        method: "PATCH",
        body: {
          ...form,
          payment_terms_days: Number(form.payment_terms_days || 0),
        },
      }),
    onSuccess: onSaved,
  });
  return (
    <Card title="Profile">
      <form
        className="grid gap-3 sm:grid-cols-2"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        {PROFILE_FIELDS.map(([key, label, type]) => (
          <Field key={key} label={label} htmlFor={`sup-${key}`}>
            <Input
              id={`sup-${key}`}
              type={type}
              disabled={!canManage}
              value={form[key] ?? ""}
              onChange={(e) =>
                setForm((f) => ({ ...f, [key]: e.target.value }))
              }
            />
          </Field>
        ))}
        {canManage ? (
          <div className="sm:col-span-2">
            <Button type="submit" disabled={save.isPending}>
              Save profile
            </Button>
          </div>
        ) : null}
      </form>
      <div className="mt-2">
        <ErrorNotice error={save.error} />
      </div>
    </Card>
  );
}

function Contacts({
  supplierId,
  canManage,
}: {
  supplierId: string;
  canManage: boolean;
}) {
  const client = useQueryClient();
  const contacts = useQuery({
    queryKey: ["supplier-contacts", supplierId],
    queryFn: () =>
      api<Paginated<SupplierContact>>("/supplier-contacts/", {
        params: { supplier: supplierId },
      }),
  });
  const empty = { name: "", role: "", phone: "", email: "" };
  const [form, setForm] = useState(empty);
  const refresh = () =>
    client.invalidateQueries({ queryKey: ["supplier-contacts", supplierId] });
  const add = useMutation({
    mutationFn: () =>
      api("/supplier-contacts/", {
        method: "POST",
        body: { ...form, supplier: supplierId },
      }),
    onSuccess: () => {
      setForm(empty);
      refresh();
    },
  });
  const remove = useMutation({
    mutationFn: (id: string) =>
      api(`/supplier-contacts/${id}/`, { method: "DELETE" }),
    onSuccess: refresh,
  });
  return (
    <Card title="Contacts">
      {contacts.isPending ? (
        <Loading />
      ) : contacts.error ? (
        <ErrorNotice error={contacts.error} />
      ) : contacts.data.results.length === 0 ? (
        <EmptyState>No contacts yet.</EmptyState>
      ) : (
        <Table head={["Name", "Role", "Phone", "Email", ""]}>
          {contacts.data.results.map((c) => (
            <tr key={c.id}>
              <Td>{c.name}</Td>
              <Td>{c.role || "—"}</Td>
              <Td>
                {c.phone ? (
                  <a
                    className="text-blue hover:underline"
                    href={`tel:${c.phone}`}
                  >
                    {c.phone}
                  </a>
                ) : (
                  "—"
                )}
              </Td>
              <Td>
                {c.email ? (
                  <a
                    className="text-blue hover:underline"
                    href={`mailto:${c.email}`}
                  >
                    {c.email}
                  </a>
                ) : (
                  "—"
                )}
              </Td>
              <Td className="text-right">
                {canManage ? (
                  <Button
                    variant="ghost"
                    onClick={() => remove.mutate(c.id)}
                    aria-label={`Remove ${c.name}`}
                  >
                    Remove
                  </Button>
                ) : null}
              </Td>
            </tr>
          ))}
        </Table>
      )}
      {canManage ? (
        <form
          className="mt-4 grid gap-3 sm:grid-cols-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (form.name.trim()) add.mutate();
          }}
        >
          <Field label="Name" htmlFor="contact-name">
            <Input
              id="contact-name"
              value={form.name}
              onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))}
            />
          </Field>
          <Field label="Role" htmlFor="contact-role">
            <Input
              id="contact-role"
              value={form.role}
              onChange={(e) => setForm((f) => ({ ...f, role: e.target.value }))}
            />
          </Field>
          <Field label="Phone" htmlFor="contact-phone">
            <Input
              id="contact-phone"
              type="tel"
              value={form.phone}
              onChange={(e) =>
                setForm((f) => ({ ...f, phone: e.target.value }))
              }
            />
          </Field>
          <Field label="Email" htmlFor="contact-email">
            <Input
              id="contact-email"
              type="email"
              value={form.email}
              onChange={(e) =>
                setForm((f) => ({ ...f, email: e.target.value }))
              }
            />
          </Field>
          <div className="sm:col-span-2">
            <Button type="submit" disabled={add.isPending}>
              Add contact
            </Button>
          </div>
        </form>
      ) : null}
      <div className="mt-2">
        <ErrorNotice error={add.error ?? remove.error} />
      </div>
    </Card>
  );
}
