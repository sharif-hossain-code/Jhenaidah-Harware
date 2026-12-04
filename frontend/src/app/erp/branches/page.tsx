"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { Badge, Button, Card, EmptyState, ErrorNotice, Field, Input, Loading, PageHeader, Table, Td } from "@/components/ui";
import { api, type Paginated } from "@/lib/api";
import { canOrganizationWide } from "@/lib/permissions";
import { useMe } from "@/lib/session";
import type { Branch } from "@/lib/types";

const schema = z.object({
  code: z.string().trim().min(1, "Required").max(20),
  name: z.string().trim().min(1, "Required").max(200),
  name_ar: z.string().trim().max(200),
  phone: z.string().trim().max(30),
  email: z.union([z.literal(""), z.string().trim().email("Enter a valid email address")]),
  address: z.string().trim(),
  address_ar: z.string().trim(),
  receipt_footer: z.string().trim(),
  receipt_footer_ar: z.string().trim(),
  is_active: z.boolean(),
});
type Values = z.infer<typeof schema>;

export default function BranchesPage() {
  const { data: me } = useMe();
  const [editing, setEditing] = useState<Branch | "new" | null>(null);
  const branches = useQuery({ queryKey: ["branches"], queryFn: () => api<Paginated<Branch>>("/branches/") });
  const canCreate = canOrganizationWide(me, "branches.manage");

  return (
    <>
      <PageHeader
        title="Branches"
        description="Stores and showrooms. Branches are archived, never deleted."
        actions={canCreate ? <Button onClick={() => setEditing("new")}>New branch</Button> : null}
      />
      {editing ? <BranchForm branch={editing === "new" ? null : editing} onDone={() => setEditing(null)} /> : null}
      <Card>
        {branches.isPending ? (
          <Loading />
        ) : branches.error ? (
          <ErrorNotice error={branches.error} />
        ) : branches.data.results.length === 0 ? (
          <EmptyState>No branches you can see yet.</EmptyState>
        ) : (
          <Table head={["Code", "Name", "Arabic name", "Phone", "Status", ""]}>
            {branches.data.results.map((b) => (
              <tr key={b.id}>
                <Td className="font-mono">{b.code}</Td>
                <Td>{b.name}</Td>
                <Td>
                  <span dir="rtl" lang="ar">
                    {b.name_ar}
                  </span>
                </Td>
                <Td>{b.phone || "—"}</Td>
                <Td>{b.is_active ? <Badge tone="success">Active</Badge> : <Badge>Archived</Badge>}</Td>
                <Td className="text-right">
                  <Button variant="ghost" onClick={() => setEditing(b)}>
                    Edit
                  </Button>
                </Td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
    </>
  );
}

function BranchForm({ branch, onDone }: { branch: Branch | null; onDone: () => void }) {
  const client = useQueryClient();
  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: branch ?? {
      code: "",
      name: "",
      name_ar: "",
      phone: "",
      email: "",
      address: "",
      address_ar: "",
      receipt_footer: "",
      receipt_footer_ar: "",
      is_active: true,
    },
  });
  const save = useMutation({
    mutationFn: (values: Values) =>
      branch
        ? api<Branch>(`/branches/${branch.id}/`, { method: "PATCH", body: values })
        : api<Branch>("/branches/", { method: "POST", body: values }),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["branches"] });
      client.invalidateQueries({ queryKey: ["auth", "me"] });
      onDone();
    },
  });

  return (
    <div className="mb-6">
      <Card title={branch ? `Edit ${branch.code}` : "New branch"}>
        <form onSubmit={handleSubmit((v) => save.mutate(v))} className="grid gap-4 sm:grid-cols-2" noValidate>
          <div className="sm:col-span-2">
            <ErrorNotice error={save.error} />
          </div>
          <Field label="Code" htmlFor="code" error={errors.code?.message} hint="Short unique code, e.g. DOH">
            <Input id="code" {...register("code")} aria-invalid={!!errors.code} />
          </Field>
          <Field label="Name" htmlFor="name" error={errors.name?.message}>
            <Input id="name" {...register("name")} aria-invalid={!!errors.name} />
          </Field>
          <Field label="Arabic name" htmlFor="name_ar" error={errors.name_ar?.message}>
            <Input id="name_ar" dir="rtl" lang="ar" {...register("name_ar")} />
          </Field>
          <Field label="Phone" htmlFor="phone" error={errors.phone?.message} hint="+974 …">
            <Input id="phone" type="tel" {...register("phone")} />
          </Field>
          <Field label="Email" htmlFor="email" error={errors.email?.message} hint="Printed on till receipts">
            <Input id="email" type="email" {...register("email")} aria-invalid={!!errors.email} />
          </Field>
          <div className="sm:col-span-2">
            <Field label="Address" htmlFor="address">
              <Input id="address" {...register("address")} />
            </Field>
          </div>
          <div className="sm:col-span-2">
            <Field label="Arabic address" htmlFor="address_ar">
              <Input id="address_ar" dir="rtl" lang="ar" {...register("address_ar")} />
            </Field>
          </div>
          <div className="sm:col-span-2">
            <Field label="Receipt footer" htmlFor="receipt_footer" hint="Printed at the foot of till receipts, e.g. your refund and exchange terms">
              <Input id="receipt_footer" {...register("receipt_footer")} />
            </Field>
          </div>
          <div className="sm:col-span-2">
            <Field label="Receipt footer in Arabic" htmlFor="receipt_footer_ar">
              <Input id="receipt_footer_ar" dir="rtl" lang="ar" {...register("receipt_footer_ar")} />
            </Field>
          </div>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" {...register("is_active")} /> Active
          </label>
          <div className="flex justify-end gap-2 sm:col-span-2">
            <Button type="button" variant="secondary" onClick={onDone}>
              Cancel
            </Button>
            <Button type="submit" disabled={save.isPending}>
              {save.isPending ? "Saving…" : "Save"}
            </Button>
          </div>
        </form>
      </Card>
    </div>
  );
}
