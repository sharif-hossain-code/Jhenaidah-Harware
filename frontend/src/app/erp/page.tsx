"use client";

import { Badge, Card, PageHeader } from "@/components/ui";
import { useMe } from "@/lib/session";

export default function OverviewPage() {
  const { data: me } = useMe();
  if (!me) return null;
  const { organization, branches, warehouses } = me.permissions;
  return (
    <>
      <PageHeader
        title={`Welcome, ${me.first_name || me.username}`}
        description="Catalogue and pricing are available. Stock, POS and the online store arrive in the next phases."
      />
      <Card title="Your access">
        {organization.length + branches.length + warehouses.length === 0 ? (
          <p className="text-sm text-muted">You have no roles yet. Ask an administrator to assign one.</p>
        ) : (
          <dl className="space-y-4 text-sm">
            {organization.length > 0 ? (
              <Scope label="Whole organization" codes={organization} />
            ) : null}
            {branches.map((b) => (
              <Scope key={b.id} label={`Branch ${b.code} · ${b.name}`} codes={b.permissions} />
            ))}
            {warehouses.map((w) => (
              <Scope key={w.id} label={`Warehouse ${w.code} · ${w.name}`} codes={w.permissions} />
            ))}
          </dl>
        )}
      </Card>
    </>
  );
}

function Scope({ label, codes }: { label: string; codes: string[] }) {
  return (
    <div>
      <dt className="font-medium">{label}</dt>
      <dd className="mt-1 flex flex-wrap gap-1">
        {codes.map((c) => (
          <Badge key={c} tone="info">
            {c}
          </Badge>
        ))}
      </dd>
    </div>
  );
}
