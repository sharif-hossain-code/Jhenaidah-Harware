"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Pager, usePageInRange } from "@/components/erp/pager";
import { StatusBadge } from "@/components/inventory/parts";
import {
  Button,
  Card,
  EmptyState,
  ErrorNotice,
  Field,
  Input,
  Loading,
  PageHeader,
  Select,
  Table,
  Td,
} from "@/components/ui";
import { api, type Paginated } from "@/lib/api";
import { formatQuantity, isDecimal } from "@/lib/decimal";
import {
  canAnywhere,
  canOrganizationWide,
  formatDateTime,
} from "@/lib/permissions";
import { useMe } from "@/lib/session";
import {
  CLAIM_STATUSES,
  coverageLabel,
  type CoverageLine,
  type WarrantyClaim,
} from "@/lib/warranty";
import { useUrlPage, useUrlState, useUrlText } from "@/lib/url-state";

export default function WarrantyPage() {
  const { data: me } = useMe();
  const [status, setStatus] = useUrlState("status", "open");
  const [search, setSearch] = useUrlText("q");
  const [page, setPage] = useUrlPage();
  const params: Record<string, string> = { page: String(page) };
  if (status) params.status = status;
  if (search.trim()) params.search = search.trim();
  const claims = useQuery({ placeholderData: keepPreviousData,
    queryKey: ["warranty-claims", params],
    queryFn: () =>
      api<Paginated<WarrantyClaim>>("/warranty-claims/", { params }),
  });
  usePageInRange(claims, page, setPage);
  return (
    <>
      <PageHeader
        title="Warranty claims"
        description="Find the original sale by its receipt, online order or invoice number. Cover comes from the policy that applied the day the goods were sold."
        actions={
          canOrganizationWide(me, "warranty.policy") ||
          canAnywhere(me, "warranty.view") ? (
            <Link
              className="text-sm text-blue hover:underline"
              href="/erp/warranty/policies"
            >
              Warranty policies
            </Link>
          ) : null
        }
      />
      {canAnywhere(me, "warranty.claim") ? <NewClaim /> : null}
      <div className="mt-6">
        <Card title="Claims">
          <div className="mb-4 flex flex-wrap items-end gap-3">
            <Field label="Status" htmlFor="claims-status">
              <Select
                id="claims-status"
                value={status}
                onChange={(e) => {
                  setStatus(e.target.value);
                  setPage(1);
                }}
              >
                <option value="">All</option>
                {CLAIM_STATUSES.map(([v, label]) => (
                  <option key={v} value={v}>
                    {label}
                  </option>
                ))}
              </Select>
            </Field>
            <Field
              label="Claim, sale, customer, SKU or serial"
              htmlFor="claims-search"
            >
              <Input
                id="claims-search"
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setPage(1);
                }}
              />
            </Field>
          </div>
          {claims.isPending ? (
            <Loading />
          ) : claims.error ? (
            <ErrorNotice error={claims.error} />
          ) : claims.data.results.length === 0 ? (
            <EmptyState>No claims match.</EmptyState>
          ) : (
            <>
              <Table stale={claims.isPlaceholderData}
                head={[
                  "Claim",
                  "Item",
                  "Customer",
                  "Sold on",
                  "Status",
                  "Taken in",
                ]}
              >
                {claims.data.results.map((c) => (
                  <tr key={c.id}>
                    <Td className="font-mono text-xs">
                      <Link
                        className="text-blue hover:underline"
                        href={`/erp/warranty/${c.id}`}
                      >
                        {c.number}
                      </Link>
                    </Td>
                    <Td>
                      {c.description}
                      <span className="block font-mono text-xs text-muted">
                        {c.sku}
                        {c.serial_number ? ` · ${c.serial_number}` : ""}
                      </span>
                    </Td>
                    <Td>{c.customer_name}</Td>
                    <Td className="text-xs">
                      {c.purchased_on}{" "}
                      <span className="block font-mono text-muted">
                        {c.source_number}
                      </span>
                    </Td>
                    <Td>
                      <StatusBadge status={c.status} label={c.status_label} />
                    </Td>
                    <Td className="whitespace-nowrap text-xs">
                      {formatDateTime(c.created_at)}
                    </Td>
                  </tr>
                ))}
              </Table>
              <Pager page={page} count={claims.data.count} onChange={setPage} />
            </>
          )}
        </Card>
      </div>
    </>
  );
}

function NewClaim() {
  const router = useRouter();
  const client = useQueryClient();
  const [number, setNumber] = useState("");
  const [looked, setLooked] = useState("");
  const [chosen, setChosen] = useState<CoverageLine | null>(null);
  const [quantity, setQuantity] = useState("1");
  const [serial, setSerial] = useState("");
  const [problem, setProblem] = useState("");
  const [phone, setPhone] = useState("");
  const lines = useQuery({
    queryKey: ["warranty-claims", "coverage", looked],
    queryFn: () =>
      api<CoverageLine[]>("/warranty-claims/coverage/", {
        params: { number: looked },
      }),
    enabled: looked !== "",
  });
  const create = useMutation({
    mutationFn: () =>
      api<WarrantyClaim>("/warranty-claims/", {
        method: "POST",
        body: {
          source_number: chosen?.source_number,
          line: chosen?.line,
          quantity,
          serial: serial.trim(),
          problem: problem.trim(),
          customer_phone: phone.trim(),
        },
      }),
    onSuccess: (c) => {
      client.invalidateQueries({ queryKey: ["warranty-claims"] });
      router.push(`/erp/warranty/${c.id}`);
    },
  });
  const serialTracked = chosen?.tracking === "serial";
  const valid =
    chosen &&
    problem.trim() &&
    isDecimal(quantity) &&
    Number(quantity) > 0 &&
    (!serialTracked || serial.trim());
  return (
    <Card title="Take in a claim">
      <form
        className="flex flex-wrap items-end gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          setChosen(null);
          setLooked(number.trim());
        }}
      >
        <Field
          label="Receipt, online order or invoice number"
          htmlFor="claim-source"
        >
          <Input
            id="claim-source"
            value={number}
            onChange={(e) => setNumber(e.target.value)}
          />
        </Field>
        <Button type="submit" variant="secondary" disabled={!number.trim()}>
          Find sale
        </Button>
      </form>
      <ErrorNotice error={lines.error} />
      {lines.data && lines.data.length === 0 ? (
        <p className="mt-3 text-sm text-muted">
          No sale with that number in your branches.
        </p>
      ) : null}
      {lines.data && lines.data.length > 0 ? (
        <div className="mt-4">
          <Table head={["Item", "Sold on", "Warranty", "Can claim", ""]}>
            {lines.data.map((l) => (
              <tr key={l.line}>
                <Td>
                  {l.description}
                  <span className="block font-mono text-xs text-muted">
                    {l.sku}
                    {l.serials.length ? ` · ${l.serials.join(", ")}` : ""}
                  </span>
                </Td>
                <Td className="text-xs">
                  {l.purchased_on} · {l.customer_name || "Walk-in"}
                </Td>
                <Td className="text-xs">
                  {coverageLabel(l)}
                  {l.policy_name ? (
                    <span className="block text-muted">{l.policy_name}</span>
                  ) : null}
                </Td>
                <Td>{formatQuantity(l.claimable)}</Td>
                <Td className="text-right">
                  <Button
                    variant={chosen?.line === l.line ? "primary" : "secondary"}
                    disabled={!l.covered || Number(l.claimable) <= 0}
                    onClick={() => setChosen(l)}
                  >
                    Claim {l.sku}
                  </Button>
                </Td>
              </tr>
            ))}
          </Table>
        </div>
      ) : null}
      {chosen ? (
        <div className="mt-4 grid gap-3 sm:grid-cols-2">
          {serialTracked ? (
            <Field label="Serial number" htmlFor="claim-serial">
              <Input
                id="claim-serial"
                className="font-mono"
                value={serial}
                onChange={(e) => setSerial(e.target.value)}
              />
            </Field>
          ) : (
            <Field label="Quantity (base units)" htmlFor="claim-qty">
              <Input
                id="claim-qty"
                inputMode="decimal"
                value={quantity}
                onChange={(e) => setQuantity(e.target.value)}
              />
            </Field>
          )}
          <Field label="Customer phone" htmlFor="claim-phone">
            <Input
              id="claim-phone"
              inputMode="tel"
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
            />
          </Field>
          <div className="sm:col-span-2">
            <Field label="Problem" htmlFor="claim-problem">
              <Input
                id="claim-problem"
                value={problem}
                onChange={(e) => setProblem(e.target.value)}
              />
            </Field>
          </div>
          <div className="flex gap-2 sm:col-span-2">
            <Button
              disabled={!valid || create.isPending}
              onClick={() => create.mutate()}
            >
              Take in claim
            </Button>
          </div>
          <div className="sm:col-span-2">
            <ErrorNotice error={create.error} />
          </div>
        </div>
      ) : null}
    </Card>
  );
}
