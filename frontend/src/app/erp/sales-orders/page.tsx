"use client";

import { useState } from "react";

import { DocumentForm } from "@/components/orders/document-form";
import { SalesDocumentList } from "@/components/orders/parts";
import { Button, PageHeader } from "@/components/ui";
import { formatPrice } from "@/lib/decimal";
import { ORDER_STATUSES, type SalesOrder } from "@/lib/orders";
import { canAnywhere } from "@/lib/permissions";
import { useMe } from "@/lib/session";

export default function SalesOrdersPage() {
  const { data: me } = useMe();
  const [creating, setCreating] = useState(false);
  return (
    <>
      <PageHeader
        title="Sales orders"
        description="Confirming an order checks the customer's credit and reserves the stock. Invoice it in parts or all at once; each invoice is due after the order's payment terms."
        actions={canAnywhere(me, "sales.create") && !creating ? <Button onClick={() => setCreating(true)}>New sales order</Button> : null}
      />
      {creating ? <DocumentForm kind="order" onCancel={() => setCreating(false)} /> : null}
      <SalesDocumentList<SalesOrder>
        path="/sales-orders/"
        basePath="/erp/sales-orders"
        statuses={ORDER_STATUSES}
        empty="No sales orders yet."
        extra={{ head: "Invoiced", cell: (o) => formatPrice(o.invoiced_total) }}
      />
    </>
  );
}
