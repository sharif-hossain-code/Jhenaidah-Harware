"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { ItemPicker, type PickedItem } from "@/components/catalog/item-picker";
import { Button, Card, ErrorNotice, Field, Input, Select, Table, Td } from "@/components/ui";
import { api } from "@/lib/api";
import { formatQuantity, isDecimal } from "@/lib/decimal";
import { usePlaces, type Quotation, type SalesOrder } from "@/lib/orders";
import type { Customer } from "@/lib/types";

import { CustomerSelect } from "./parts";

type Draft = { key: number; variant: string; sku: string; name: string; unit: string; unitCode: string; quantity: string; discount: string };
type Contact = { id: string; name: string; is_primary: boolean; is_active: boolean };
type Address = { id: string; label: string; text: string; is_default: boolean; is_active: boolean };

let nextKey = 1;

/**
 * A new quotation or sales order, or changes to a draft quotation. Prices are not
 * entered here: the backend prices each line from the customer's price lists. A
 * discount needs permission on an order, or the manager's approval on a quotation.
 */
export function DocumentForm({ kind, quotation, onCancel }: { kind: "quotation" | "order"; quotation?: Quotation; onCancel: () => void }) {
  const router = useRouter();
  const client = useQueryClient();
  const places = usePlaces();
  const [customerId, setCustomerId] = useState(quotation?.customer ?? "");
  const [customer, setCustomer] = useState<Pick<Customer, "id" | "name"> | null>(quotation ? { id: quotation.customer, name: quotation.customer_name } : null);
  const [branch, setBranch] = useState(quotation?.branch ?? "");
  const [warehouse, setWarehouse] = useState(quotation?.warehouse ?? "");
  const [contact, setContact] = useState(quotation?.contact ?? "");
  const [address, setAddress] = useState(quotation?.address ?? "");
  const [project, setProject] = useState(quotation?.project_name ?? "");
  const [reference, setReference] = useState(quotation?.customer_reference ?? "");
  const [termsDays, setTermsDays] = useState(quotation ? String(quotation.payment_terms_days) : "");
  const [validUntil, setValidUntil] = useState(quotation?.valid_until ?? "");
  const [terms, setTerms] = useState(quotation?.terms ?? "");
  const [note, setNote] = useState(quotation?.note ?? "");
  const [lines, setLines] = useState<Draft[]>(
    (quotation?.lines ?? []).map((l) => ({
      key: nextKey++,
      variant: l.variant,
      sku: l.sku,
      name: l.description,
      unit: l.unit,
      unitCode: l.unit_code,
      quantity: formatQuantity(l.quantity),
      discount: Number(l.discount_percent) > 0 ? formatQuantity(l.discount_percent) : "",
    })),
  );
  const [item, setItem] = useState<PickedItem | null>(null);
  const [pickerKey, setPickerKey] = useState(0);
  const [unit, setUnit] = useState("");
  const [quantity, setQuantity] = useState("");
  const [discount, setDiscount] = useState("");

  const contacts = useQuery({
    queryKey: ["customer-contacts", customerId],
    queryFn: () => api<Contact[]>("/customer-contacts/", { params: { customer: customerId, is_active: "true" } }),
    enabled: Boolean(customerId),
  });
  const addresses = useQuery({
    queryKey: ["customer-addresses", customerId],
    queryFn: () => api<Address[]>("/customer-addresses/", { params: { customer: customerId, is_active: "true" } }),
    enabled: Boolean(customerId),
  });

  const path = kind === "quotation" ? "/quotations/" : "/sales-orders/";
  const save = useMutation({
    mutationFn: () => {
      const body = {
        customer: customerId,
        branch,
        warehouse,
        contact: contact || null,
        address: address || null,
        project_name: project,
        customer_reference: reference,
        payment_terms_days: termsDays === "" ? null : Number(termsDays),
        terms,
        note,
        ...(kind === "quotation" ? { valid_until: validUntil || null } : {}),
        lines: lines.map((l) => ({
          variant: l.variant,
          unit: l.unit,
          quantity: l.quantity,
          ...(l.discount ? { discount_percent: l.discount } : {}),
        })),
      };
      return quotation ? api<Quotation>(`/quotations/${quotation.id}/`, { method: "PUT", body }) : api<Quotation | SalesOrder>(path, { method: "POST", body });
    },
    onSuccess: (doc) => {
      client.invalidateQueries({ queryKey: [path.replaceAll("/", "")] });
      if (quotation) {
        client.setQueryData(["quotations", quotation.id], doc);
        onCancel();
      } else {
        router.push(`/erp/${kind === "quotation" ? "quotations" : "sales-orders"}/${doc.id}`);
      }
    },
  });

  const canAdd = item && unit && isDecimal(quantity) && Number(quantity) > 0 && (!discount || isDecimal(discount, 2));
  const ready = customerId && branch && warehouse && lines.length > 0 && (termsDays === "" || /^\d+$/.test(termsDays));
  const title = quotation ? `Edit ${quotation.number}` : kind === "quotation" ? "New quotation" : "New sales order";

  return (
    <div className="mb-6">
      <Card title={title}>
        <div className="mb-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <CustomerSelect
            id={`${kind}-customer`}
            value={customerId}
            onChange={(c) => {
              setCustomerId(c?.id ?? "");
              setCustomer(c);
              setContact("");
              setAddress("");
            }}
          />
          <Field label="Branch" htmlFor={`${kind}-branch`}>
            <Select id={`${kind}-branch`} value={branch} onChange={(e) => setBranch(e.target.value)}>
              <option value="">Choose…</option>
              {(places.data?.branches ?? []).map((b) => (
                <option key={b.id} value={b.id}>
                  {b.code} · {b.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Supply from" htmlFor={`${kind}-warehouse`}>
            <Select id={`${kind}-warehouse`} value={warehouse} onChange={(e) => setWarehouse(e.target.value)}>
              <option value="">Choose…</option>
              {(places.data?.warehouses ?? []).map((w) => (
                <option key={w.id} value={w.id}>
                  {w.code} · {w.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Payment terms (days)" htmlFor={`${kind}-terms-days`} hint="Empty: the customer's terms">
            <Input id={`${kind}-terms-days`} inputMode="numeric" value={termsDays} onChange={(e) => setTermsDays(e.target.value)} />
          </Field>
          <Field label="Contact" htmlFor={`${kind}-contact`}>
            <Select id={`${kind}-contact`} value={contact} onChange={(e) => setContact(e.target.value)} disabled={!customerId}>
              <option value="">None</option>
              {(contacts.data ?? []).map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                  {c.is_primary ? " (primary)" : ""}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Deliver to" htmlFor={`${kind}-address`}>
            <Select id={`${kind}-address`} value={address} onChange={(e) => setAddress(e.target.value)} disabled={!customerId}>
              <option value="">None</option>
              {(addresses.data ?? []).map((a) => (
                <option key={a.id} value={a.id}>
                  {a.label}: {a.text}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Project" htmlFor={`${kind}-project`}>
            <Input id={`${kind}-project`} value={project} onChange={(e) => setProject(e.target.value)} />
          </Field>
          <Field label="Customer reference" htmlFor={`${kind}-reference`}>
            <Input id={`${kind}-reference`} value={reference} onChange={(e) => setReference(e.target.value)} />
          </Field>
          {kind === "quotation" ? (
            <Field label="Valid until" htmlFor={`${kind}-valid`} hint="Empty: 14 days">
              <Input id={`${kind}-valid`} type="date" value={validUntil} onChange={(e) => setValidUntil(e.target.value)} />
            </Field>
          ) : null}
          <Field label="Terms and conditions" htmlFor={`${kind}-terms`}>
            <Input id={`${kind}-terms`} value={terms} onChange={(e) => setTerms(e.target.value)} />
          </Field>
          <Field label="Note" htmlFor={`${kind}-note`}>
            <Input id={`${kind}-note`} value={note} onChange={(e) => setNote(e.target.value)} />
          </Field>
        </div>

        {lines.length ? (
          <Table head={["SKU", "Item", "Quantity", "Discount", ""]}>
            {lines.map((l) => (
              <tr key={l.key}>
                <Td className="font-mono text-xs">{l.sku}</Td>
                <Td>{l.name}</Td>
                <Td>
                  {formatQuantity(l.quantity)} {l.unitCode}
                </Td>
                <Td>{l.discount ? `${l.discount} %` : "—"}</Td>
                <Td className="text-right">
                  <Button variant="ghost" onClick={() => setLines(lines.filter((x) => x.key !== l.key))} aria-label={`Remove ${l.sku}`}>
                    Remove
                  </Button>
                </Td>
              </tr>
            ))}
          </Table>
        ) : (
          <p className="text-sm text-muted">No lines yet. Find an item to add it.</p>
        )}

        <div className="mt-4 grid gap-3 rounded-md border border-border p-3 sm:grid-cols-2 lg:grid-cols-6 lg:items-end">
          <div className="sm:col-span-2">
            <ItemPicker
              key={pickerKey}
              id={`${kind}-item`}
              onPick={(p) => {
                setItem(p);
                setUnit(p?.scannedUnitId ?? p?.product.base_unit ?? "");
              }}
            />
          </div>
          <Field label="Unit" htmlFor={`${kind}-unit`}>
            <Select id={`${kind}-unit`} value={unit} onChange={(e) => setUnit(e.target.value)} disabled={!item}>
              {(item?.units ?? []).map((u) => (
                <option key={u.id} value={u.id}>
                  {u.code}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Quantity" htmlFor={`${kind}-qty`}>
            <Input id={`${kind}-qty`} inputMode="decimal" value={quantity} onChange={(e) => setQuantity(e.target.value)} />
          </Field>
          <Field label="Discount %" htmlFor={`${kind}-discount`}>
            <Input id={`${kind}-discount`} inputMode="decimal" value={discount} onChange={(e) => setDiscount(e.target.value)} />
          </Field>
          <Button
            type="button"
            variant="secondary"
            disabled={!canAdd}
            onClick={() => {
              if (!item) return;
              const u = item.units.find((x) => x.id === unit);
              setLines([
                ...lines,
                { key: nextKey++, variant: item.variant.id, sku: item.variant.sku, name: item.variant.display_name, unit, unitCode: u?.code ?? "", quantity, discount },
              ]);
              setItem(null);
              setQuantity("");
              setDiscount("");
              setPickerKey((k) => k + 1);
            }}
          >
            Add line
          </Button>
        </div>

        <div className="mt-4">
          <ErrorNotice error={save.error ?? places.error} />
        </div>
        <div className="mt-4 flex flex-wrap justify-end gap-2">
          {customer ? <span className="mr-auto self-center text-sm text-muted">For {customer.name}</span> : null}
          <Button type="button" variant="secondary" onClick={onCancel}>
            Cancel
          </Button>
          <Button type="button" disabled={!ready || save.isPending} onClick={() => save.mutate()}>
            {quotation ? "Save changes" : kind === "quotation" ? "Create quotation" : "Create order"}
          </Button>
        </div>
      </Card>
    </div>
  );
}
