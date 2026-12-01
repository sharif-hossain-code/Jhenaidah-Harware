"use client";

import { useRouter } from "next/navigation";

import { AccountingNav } from "@/components/accounting/nav";
import { JournalForm } from "@/components/accounting/journal-form";
import { BackLink } from "@/components/inventory/parts";
import { Card, PageHeader } from "@/components/ui";

export default function NewJournalPage() {
  const router = useRouter();
  return (
    <>
      <BackLink href="/erp/accounting/journals">Journals</BackLink>
      <PageHeader title="New journal" description="Saved as a draft. Nothing reaches the ledger until it is posted." />
      <AccountingNav />
      <Card>
        <JournalForm onSaved={(j) => router.push(`/erp/accounting/journals/${j.id}`)} />
      </Card>
    </>
  );
}
