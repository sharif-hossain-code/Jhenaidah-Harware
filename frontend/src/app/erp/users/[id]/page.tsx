"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState, type FormEvent } from "react";

import { Badge, Button, Card, EmptyState, ErrorNotice, Field, Input, Loading, PageHeader, Select, Table, Td } from "@/components/ui";
import { api, type Paginated } from "@/lib/api";
import { canOrganizationWide, formatDateTime } from "@/lib/permissions";
import { useMe } from "@/lib/session";
import type { Branch, Role, RoleAssignment, StaffUser, Warehouse } from "@/lib/types";

export default function UserDetailPage() {
  const { id } = useParams<{ id: string }>();
  const { data: me } = useMe();
  const user = useQuery({ queryKey: ["users", id], queryFn: () => api<StaffUser>(`/users/${id}/`) });
  const canManage = canOrganizationWide(me, "users.manage");

  if (user.isPending) return <Loading />;
  if (user.error) return <ErrorNotice error={user.error} />;
  const u = user.data;
  return (
    <>
      <p className="mb-2 text-sm">
        <Link href="/erp/users" className="text-blue hover:underline">
          ← Users
        </Link>
      </p>
      <PageHeader
        title={u.username}
        description={`Joined ${formatDateTime(u.date_joined)} · Last sign-in ${formatDateTime(u.last_login)}`}
        actions={u.is_active ? <Badge tone="success">Active</Badge> : <Badge tone="danger">Deactivated</Badge>}
      />
      <div className="grid gap-6 lg:grid-cols-2">
        <Details user={u} canManage={canManage} isSelf={me?.id === u.id} />
        <Assignments userId={u.id} canManage={canManage} />
      </div>
    </>
  );
}

function Details({ user, canManage, isSelf }: { user: StaffUser; canManage: boolean; isSelf: boolean }) {
  const client = useQueryClient();
  const [form, setForm] = useState({
    first_name: user.first_name,
    last_name: user.last_name,
    email: user.email,
    phone: user.phone,
    password: "",
  });
  const [saved, setSaved] = useState(false);
  const save = useMutation({
    mutationFn: (body: Partial<StaffUser> & { password?: string }) =>
      api<StaffUser>(`/users/${user.id}/`, { method: "PATCH", body }),
    onSuccess: (updated) => {
      client.setQueryData(["users", user.id], updated);
      client.invalidateQueries({ queryKey: ["users"] });
      setForm((f) => ({ ...f, password: "" }));
      setSaved(true);
    },
  });
  const set = (key: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) => {
    setSaved(false);
    setForm((f) => ({ ...f, [key]: e.target.value }));
  };

  function submit(event: FormEvent) {
    event.preventDefault();
    const { password, ...rest } = form;
    save.mutate(password ? { ...rest, password } : rest);
  }

  return (
    <Card title="Details">
      <form onSubmit={submit} className="grid gap-4 sm:grid-cols-2">
        <div className="sm:col-span-2">
          <ErrorNotice error={save.error} />
          {saved ? <p className="text-sm text-success">Saved.</p> : null}
        </div>
        <Field label="First name" htmlFor="first_name">
          <Input id="first_name" value={form.first_name} onChange={set("first_name")} disabled={!canManage} />
        </Field>
        <Field label="Last name" htmlFor="last_name">
          <Input id="last_name" value={form.last_name} onChange={set("last_name")} disabled={!canManage} />
        </Field>
        <Field label="Email" htmlFor="email">
          <Input id="email" type="email" value={form.email} onChange={set("email")} disabled={!canManage} />
        </Field>
        <Field label="Phone" htmlFor="phone">
          <Input id="phone" type="tel" value={form.phone} onChange={set("phone")} disabled={!canManage} />
        </Field>
        {canManage ? (
          <>
            <Field label="Set a new password" htmlFor="password" hint="Leave blank to keep the current one.">
              <Input id="password" type="password" value={form.password} onChange={set("password")} autoComplete="new-password" />
            </Field>
            <div className="flex flex-wrap items-end justify-end gap-2">
              {!isSelf ? (
                <Button
                  type="button"
                  variant={user.is_active ? "danger" : "secondary"}
                  onClick={() => save.mutate({ is_active: !user.is_active })}
                >
                  {user.is_active ? "Deactivate" : "Reactivate"}
                </Button>
              ) : null}
              <Button type="submit" disabled={save.isPending}>
                Save
              </Button>
            </div>
          </>
        ) : null}
      </form>
    </Card>
  );
}

const SCOPE_LABEL = { organization: "Whole organization", branch: "Branch", warehouse: "Warehouse" };

function Assignments({ userId, canManage }: { userId: string; canManage: boolean }) {
  const client = useQueryClient();
  const key = ["users", userId, "assignments"];
  const assignments = useQuery({
    queryKey: key,
    queryFn: () => api<RoleAssignment[]>(`/users/${userId}/role-assignments/`),
  });
  const remove = useMutation({
    mutationFn: (assignmentId: string) =>
      api(`/users/${userId}/role-assignments/${assignmentId}/`, { method: "DELETE" }),
    onSuccess: () => client.invalidateQueries({ queryKey: key }),
  });

  return (
    <Card title="Roles and access">
      <ErrorNotice error={remove.error} />
      {assignments.isPending ? (
        <Loading />
      ) : assignments.error ? (
        <ErrorNotice error={assignments.error} />
      ) : assignments.data.length === 0 ? (
        <EmptyState>No roles assigned. This user can sign in but cannot do anything.</EmptyState>
      ) : (
        <Table head={["Role", "Scope", ""]}>
          {assignments.data.map((a) => (
            <tr key={a.id}>
              <Td className="font-medium">{a.role_name}</Td>
              <Td>
                {SCOPE_LABEL[a.scope_type]}
                {a.branch_name ? ` · ${a.branch_name}` : ""}
                {a.warehouse_name ? ` · ${a.warehouse_name}` : ""}
              </Td>
              <Td className="text-right">
                {canManage ? (
                  <Button variant="ghost" onClick={() => remove.mutate(a.id)} disabled={remove.isPending}>
                    Remove
                  </Button>
                ) : null}
              </Td>
            </tr>
          ))}
        </Table>
      )}
      {canManage ? <AddAssignment userId={userId} onAdded={() => client.invalidateQueries({ queryKey: key })} /> : null}
    </Card>
  );
}

function AddAssignment({ userId, onAdded }: { userId: string; onAdded: () => void }) {
  const [role, setRole] = useState("");
  const [scope, setScope] = useState<"organization" | "branch" | "warehouse">("branch");
  const [target, setTarget] = useState("");
  const roles = useQuery({ queryKey: ["roles"], queryFn: () => api<Role[]>("/roles/") });
  const branches = useQuery({ queryKey: ["branches"], queryFn: () => api<Paginated<Branch>>("/branches/") });
  const warehouses = useQuery({ queryKey: ["warehouses"], queryFn: () => api<Paginated<Warehouse>>("/warehouses/") });
  const add = useMutation({
    mutationFn: () =>
      api(`/users/${userId}/role-assignments/`, {
        method: "POST",
        body: {
          role,
          scope_type: scope,
          branch: scope === "branch" ? target : null,
          warehouse: scope === "warehouse" ? target : null,
        },
      }),
    onSuccess: () => {
      setTarget("");
      onAdded();
    },
  });
  const targets = scope === "branch" ? branches.data?.results : scope === "warehouse" ? warehouses.data?.results : [];

  function submit(event: FormEvent) {
    event.preventDefault();
    add.mutate();
  }

  return (
    <form onSubmit={submit} className="mt-5 grid gap-3 border-t border-border pt-4 sm:grid-cols-3">
      <div className="sm:col-span-3">
        <h3 className="text-sm font-semibold">Assign a role</h3>
        <ErrorNotice error={add.error} />
      </div>
      <Field label="Role" htmlFor="assign-role">
        <Select id="assign-role" required value={role} onChange={(e) => setRole(e.target.value)}>
          <option value="">Choose…</option>
          {roles.data?.map((r) => (
            <option key={r.id} value={r.id}>
              {r.name}
            </option>
          ))}
        </Select>
      </Field>
      <Field label="Scope" htmlFor="assign-scope">
        <Select
          id="assign-scope"
          value={scope}
          onChange={(e) => {
            setScope(e.target.value as typeof scope);
            setTarget("");
          }}
        >
          <option value="branch">Branch</option>
          <option value="warehouse">Warehouse</option>
          <option value="organization">Whole organization</option>
        </Select>
      </Field>
      {scope !== "organization" ? (
        <Field label={scope === "branch" ? "Branch" : "Warehouse"} htmlFor="assign-target">
          <Select id="assign-target" required value={target} onChange={(e) => setTarget(e.target.value)}>
            <option value="">Choose…</option>
            {targets?.map((t) => (
              <option key={t.id} value={t.id}>
                {t.code} · {t.name}
              </option>
            ))}
          </Select>
        </Field>
      ) : (
        <div />
      )}
      <div className="flex justify-end sm:col-span-3">
        <Button type="submit" disabled={add.isPending}>
          Assign
        </Button>
      </div>
    </form>
  );
}
