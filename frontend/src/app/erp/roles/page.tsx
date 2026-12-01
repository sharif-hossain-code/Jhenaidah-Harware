"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";

import { Badge, Button, Card, ErrorNotice, Loading, PageHeader, Table, Td } from "@/components/ui";
import { api } from "@/lib/api";
import { canOrganizationWide } from "@/lib/permissions";
import { useMe } from "@/lib/session";
import type { Role } from "@/lib/types";

export default function RolesPage() {
  const { data: me } = useMe();
  const roles = useQuery({ queryKey: ["roles"], queryFn: () => api<Role[]>("/roles/") });
  return (
    <>
      <PageHeader
        title="Roles"
        description="A role is a set of permissions. Assign roles to users per branch, warehouse or organization."
        actions={
          canOrganizationWide(me, "roles.manage") ? (
            <Link href="/erp/roles/new">
              <Button tabIndex={-1}>New role</Button>
            </Link>
          ) : null
        }
      />
      <Card>
        {roles.isPending ? (
          <Loading />
        ) : roles.error ? (
          <ErrorNotice error={roles.error} />
        ) : (
          <Table head={["Role", "Description", "Permissions", "Assigned", ""]}>
            {roles.data.map((r) => (
              <tr key={r.id}>
                <Td>
                  <Link href={`/erp/roles/${r.id}`} className="font-medium text-blue hover:underline">
                    {r.name}
                  </Link>
                </Td>
                <Td className="text-muted">{r.description || "—"}</Td>
                <Td>{r.permissions.length}</Td>
                <Td>{r.assignment_count}</Td>
                <Td>{r.is_system ? <Badge>Default</Badge> : <Badge tone="info">Custom</Badge>}</Td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
    </>
  );
}
