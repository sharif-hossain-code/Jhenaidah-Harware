"use client";

import { useState } from "react";

import { DocumentForm } from "@/components/orders/document-form";
import { SalesDocumentList } from "@/components/orders/parts";
import { Button, PageHeader } from "@/components/ui";
import { QUOTATION_STATUSES, type Quotation } from "@/lib/orders";
import { canAnywhere } from "@/lib/permissions";
import { useMe } from "@/lib/session";

export default function QuotationsPage() {
  const { data: me } = useMe();
  const [creating, setCreating] = useState(false);
  return (
    <>
      <PageHeader
        title="Quotations"
        description="Prices are fixed when the quotation is made. Discounts beyond the price list wait for a manager's approval; an accepted quotation becomes a sales order line for line."
        actions={canAnywhere(me, "sales.create") && !creating ? <Button onClick={() => setCreating(true)}>New quotation</Button> : null}
      />
      {creating ? <DocumentForm kind="quotation" onCancel={() => setCreating(false)} /> : null}
      <SalesDocumentList<Quotation>
        path="/quotations/"
        basePath="/erp/quotations"
        statuses={QUOTATION_STATUSES}
        empty="No quotations yet."
        extra={{ head: "Valid until", cell: (q) => <span className={q.is_expired ? "text-danger" : ""}>{q.valid_until}</span> }}
      />
    </>
  );
}
