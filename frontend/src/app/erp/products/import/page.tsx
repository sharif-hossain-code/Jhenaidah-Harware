"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState, type FormEvent } from "react";

import { Badge, Button, Card, ErrorNotice, Field, Input, PageHeader, Table, Td } from "@/components/ui";
import { api } from "@/lib/api";
import type { ImportReport } from "@/lib/types";

const COLUMNS = [
  ["sku", "Required. Existing SKUs are updated; new SKUs are created."],
  ["product_ref", "Rows with the same value become variants of one new product."],
  ["name, name_ar, description", "Product text. Name is required for a new product."],
  ["category", "Category slug or name (must exist)."],
  ["brand", "Brand name (must exist)."],
  ["product_type", "stocked, non_stocked or service."],
  ["base_unit", "Unit code such as m2, bag, kg. Required for a new product."],
  ["attributes", "Options, e.g. colour=Beige; size=60x60"],
  ["barcode", "One barcode for the base unit."],
  ["retail_price, wholesale_price, minimum_price", "QAR per base unit, up to 4 decimal places."],
  ["purchase_price, standard_cost", "Needs permission to see costs."],
  ["warranty_months, weight_kg, is_active", "Optional. is_active takes yes or no."],
];

export default function ImportPage() {
  const client = useQueryClient();
  const [file, setFile] = useState<File | null>(null);
  const [report, setReport] = useState<ImportReport | null>(null);
  const run = useMutation({
    mutationFn: (dryRun: boolean) => {
      const body = new FormData();
      body.append("file", file as File);
      body.append("dry_run", dryRun ? "true" : "false");
      return api<ImportReport>("/products/import/", { method: "POST", body });
    },
    onSuccess: (result) => {
      setReport(result);
      if (result.saved) client.invalidateQueries({ queryKey: ["products"] });
    },
  });

  function check(event: FormEvent) {
    event.preventDefault();
    if (file) run.mutate(true);
  }

  const canSave = report && report.dry_run && report.errors.length === 0;
  return (
    <>
      <p className="mb-2 text-sm">
        <Link href="/erp/products" className="text-blue hover:underline">
          ← Products
        </Link>
      </p>
      <PageHeader
        title="Import products"
        description="Upload a CSV or Excel (.xlsx) file. The file is checked first; nothing is saved unless every row is valid."
      />
      <div className="grid gap-6 lg:grid-cols-[3fr_2fr]">
        <Card title="1. Check the file">
          <form onSubmit={check} className="space-y-4">
            <Field label="File" htmlFor="import-file" hint="Up to 5,000 rows and 5 MB. Tip: export first and edit that file.">
              <Input
                id="import-file"
                type="file"
                accept=".csv,.xlsx"
                onChange={(e) => {
                  setFile(e.target.files?.[0] ?? null);
                  setReport(null);
                }}
              />
            </Field>
            <ErrorNotice error={run.error} />
            <Button type="submit" disabled={!file || run.isPending}>
              {run.isPending ? "Checking…" : "Check file"}
            </Button>
          </form>
          {report ? <ReportView report={report} /> : null}
          {canSave ? (
            <div className="mt-4 border-t border-border pt-4">
              <h3 className="mb-2 text-sm font-semibold">2. Import</h3>
              <Button disabled={run.isPending} onClick={() => run.mutate(false)}>
                Import {report.rows} rows
              </Button>
            </div>
          ) : null}
        </Card>
        <Card title="Columns">
          <dl className="space-y-2 text-sm">
            {COLUMNS.map(([name, help]) => (
              <div key={name}>
                <dt className="font-mono text-xs font-semibold">{name}</dt>
                <dd className="text-muted">{help}</dd>
              </div>
            ))}
          </dl>
        </Card>
      </div>
    </>
  );
}

function ReportView({ report }: { report: ImportReport }) {
  return (
    <div className="mt-6 space-y-3" aria-live="polite">
      <p className="text-sm">
        {report.saved ? (
          <Badge tone="success">Imported</Badge>
        ) : report.errors.length ? (
          <Badge tone="danger">{report.errors.length} problems, nothing saved</Badge>
        ) : (
          <Badge tone="info">Ready to import</Badge>
        )}{" "}
        {report.rows} rows: {report.created_products} new products, {report.created_variants} new SKUs,{" "}
        {report.updated_variants} updated SKUs.
      </p>
      {report.errors.length ? (
        <Table head={["Row", "Column", "Problem"]}>
          {report.errors.map((e) => (
            <tr key={`${e.row}-${e.column}`}>
              <Td>{e.row}</Td>
              <Td className="font-mono text-xs">{e.column}</Td>
              <Td>{e.message}</Td>
            </tr>
          ))}
        </Table>
      ) : null}
    </div>
  );
}
