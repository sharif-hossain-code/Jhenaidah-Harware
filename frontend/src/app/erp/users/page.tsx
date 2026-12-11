"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { Pager, usePageInRange } from "@/components/erp/pager";
import { Badge, Button, Card, EmptyState, ErrorNotice, Field, Input, Loading, PageHeader, Table, Td } from "@/components/ui";
import { api, type Paginated } from "@/lib/api";
import { canOrganizationWide, formatDateTime } from "@/lib/permissions";
import { useMe } from "@/lib/session";
import type { StaffUser } from "@/lib/types";
import { useUrlPage, useUrlText } from "@/lib/url-state";

export default function UsersPage() {
  const { data: me } = useMe();
  const [search, setSearch] = useUrlText("q");
  const [page, setPage] = useUrlPage();
  const [creating, setCreating] = useState(false);
  const users = useQuery({ placeholderData: keepPreviousData,
    queryKey: ["users", search, page],
    queryFn: () => api<Paginated<StaffUser>>("/users/", { params: { search, page: String(page) } }),
  });
  usePageInRange(users, page, setPage);

  return (
    <>
      <PageHeader
        title="Users"
        description="Staff accounts. Access comes from role assignments on each user."
        actions={
          canOrganizationWide(me, "users.manage") ? <Button onClick={() => setCreating(true)}>New user</Button> : null
        }
      />
      {creating ? <CreateUser onDone={() => setCreating(false)} /> : null}
      <Card>
        <div className="mb-4 max-w-xs">
          <label htmlFor="search" className="sr-only">
            Search users
          </label>
          <Input
            id="search"
            type="search"
            placeholder="Search name, username or email"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
          />
        </div>
        {users.isPending ? (
          <Loading />
        ) : users.error ? (
          <ErrorNotice error={users.error} />
        ) : users.data.results.length === 0 ? (
          <EmptyState>No users found.</EmptyState>
        ) : (
          <>
            <Table stale={users.isPlaceholderData} head={["Username", "Name", "Email", "Last sign-in", "Status"]}>
              {users.data.results.map((u) => (
                <tr key={u.id}>
                  <Td>
                    <Link href={`/erp/users/${u.id}`} className="font-medium text-blue hover:underline">
                      {u.username}
                    </Link>
                  </Td>
                  <Td>{[u.first_name, u.last_name].filter(Boolean).join(" ") || "—"}</Td>
                  <Td>{u.email || "—"}</Td>
                  <Td>{formatDateTime(u.last_login)}</Td>
                  <Td>{u.is_active ? <Badge tone="success">Active</Badge> : <Badge>Deactivated</Badge>}</Td>
                </tr>
              ))}
            </Table>
            <Pager page={page} count={users.data.count} onChange={setPage} />
          </>
        )}
      </Card>
    </>
  );
}

function CreateUser({ onDone }: { onDone: () => void }) {
  const router = useRouter();
  const client = useQueryClient();
  const [form, setForm] = useState({ username: "", first_name: "", last_name: "", email: "", password: "" });
  const create = useMutation({
    mutationFn: () => api<StaffUser>("/users/", { method: "POST", body: form }),
    onSuccess: (user) => {
      client.invalidateQueries({ queryKey: ["users"] });
      router.push(`/erp/users/${user.id}`);
    },
  });
  const set = (key: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) =>
    setForm((f) => ({ ...f, [key]: e.target.value }));

  function submit(event: FormEvent) {
    event.preventDefault();
    create.mutate();
  }

  return (
    <div className="mb-6">
      <Card title="New user">
        <form onSubmit={submit} className="grid gap-4 sm:grid-cols-2">
          <div className="sm:col-span-2">
            <ErrorNotice error={create.error} />
          </div>
          <Field label="Username" htmlFor="new-username">
            <Input id="new-username" required value={form.username} onChange={set("username")} autoComplete="off" />
          </Field>
          <Field label="Email" htmlFor="new-email" hint="Used for password reset.">
            <Input id="new-email" type="email" value={form.email} onChange={set("email")} />
          </Field>
          <Field label="First name" htmlFor="new-first">
            <Input id="new-first" value={form.first_name} onChange={set("first_name")} />
          </Field>
          <Field label="Last name" htmlFor="new-last">
            <Input id="new-last" value={form.last_name} onChange={set("last_name")} />
          </Field>
          <Field label="Initial password" htmlFor="new-password" hint="Share it securely; the user should change it.">
            <Input id="new-password" type="password" required value={form.password} onChange={set("password")} autoComplete="new-password" />
          </Field>
          <div className="flex items-end justify-end gap-2">
            <Button type="button" variant="secondary" onClick={onDone}>
              Cancel
            </Button>
            <Button type="submit" disabled={create.isPending}>
              Create and assign roles
            </Button>
          </div>
        </form>
      </Card>
    </div>
  );
}
