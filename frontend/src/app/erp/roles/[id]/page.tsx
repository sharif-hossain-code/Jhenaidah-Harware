"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useMemo, useState, type FormEvent } from "react";

import { Button, Card, ErrorNotice, Field, Input, Loading, PageHeader } from "@/components/ui";
import { api } from "@/lib/api";
import { canOrganizationWide } from "@/lib/permissions";
import { useMe } from "@/lib/session";
import type { Permission, Role } from "@/lib/types";

export default function RoleEditorPage() {
  const { id } = useParams<{ id: string }>();
  const isNew = id === "new";
  const role = useQuery({ queryKey: ["roles", id], queryFn: () => api<Role>(`/roles/${id}/`), enabled: !isNew });
  const permissions = useQuery({ queryKey: ["permissions"], queryFn: () => api<Permission[]>("/permissions/") });

  if ((!isNew && role.isPending) || permissions.isPending) return <Loading />;
  if (role.error || permissions.error) return <ErrorNotice error={role.error ?? permissions.error} />;
  return <RoleForm role={isNew ? null : (role.data ?? null)} catalog={permissions.data ?? []} />;
}

function RoleForm({ role, catalog }: { role: Role | null; catalog: Permission[] }) {
  const router = useRouter();
  const client = useQueryClient();
  const { data: me } = useMe();
  const editable = canOrganizationWide(me, "roles.manage");
  const [name, setName] = useState(role?.name ?? "");
  const [description, setDescription] = useState(role?.description ?? "");
  const [selected, setSelected] = useState<Set<string>>(new Set(role?.permissions ?? []));
  const modules = useMemo(() => {
    const grouped = new Map<string, Permission[]>();
    for (const p of catalog) grouped.set(p.module, [...(grouped.get(p.module) ?? []), p]);
    return [...grouped.entries()];
  }, [catalog]);

  const save = useMutation({
    mutationFn: () => {
      const body = { name, description, permissions: [...selected].sort() };
      return role
        ? api<Role>(`/roles/${role.id}/`, { method: "PATCH", body })
        : api<Role>("/roles/", { method: "POST", body });
    },
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["roles"] });
      client.invalidateQueries({ queryKey: ["auth", "me"] });
      router.push("/erp/roles");
    },
  });

  function toggle(code: string) {
    setSelected((current) => {
      const next = new Set(current);
      if (next.has(code)) next.delete(code);
      else next.add(code);
      return next;
    });
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    save.mutate();
  }

  return (
    <>
      <p className="mb-2 text-sm">
        <Link href="/erp/roles" className="text-blue hover:underline">
          ← Roles
        </Link>
      </p>
      <PageHeader
        title={role ? role.name : "New role"}
        description="You can only grant permissions you hold yourself across the whole organization."
      />
      <form onSubmit={submit} className="space-y-6">
        <ErrorNotice error={save.error} />
        <Card>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Name" htmlFor="role-name" hint={role?.is_system ? "Default role names cannot change." : undefined}>
              <Input
                id="role-name"
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                disabled={!editable || role?.is_system}
              />
            </Field>
            <Field label="Description" htmlFor="role-description">
              <Input id="role-description" value={description} onChange={(e) => setDescription(e.target.value)} disabled={!editable} />
            </Field>
          </div>
        </Card>
        <Card title={`Permissions (${selected.size})`}>
          <div className="grid gap-6 sm:grid-cols-2 lg:grid-cols-3">
            {modules.map(([module, perms]) => (
              <fieldset key={module}>
                <legend className="mb-2 text-sm font-semibold capitalize">{module}</legend>
                <div className="space-y-1.5">
                  {perms.map((p) => (
                    <label key={p.code} className="flex items-start gap-2 text-sm">
                      <input
                        type="checkbox"
                        className="mt-0.5"
                        checked={selected.has(p.code)}
                        onChange={() => toggle(p.code)}
                        disabled={!editable}
                      />
                      <span>
                        {p.description}
                        <span className="block font-mono text-xs text-muted">{p.code}</span>
                      </span>
                    </label>
                  ))}
                </div>
              </fieldset>
            ))}
          </div>
        </Card>
        {editable ? (
          <div className="flex justify-end gap-2">
            <Link href="/erp/roles">
              <Button type="button" variant="secondary" tabIndex={-1}>
                Cancel
              </Button>
            </Link>
            <Button type="submit" disabled={save.isPending}>
              {save.isPending ? "Saving…" : "Save role"}
            </Button>
          </div>
        ) : null}
      </form>
    </>
  );
}
