"use client";

import { useState } from "react";

import { ItemPicker, type PickedItem } from "@/components/catalog/item-picker";
import { Button, Field, Input, Select, Table, Td } from "@/components/ui";
import { formatQuantity, isDecimal } from "@/lib/decimal";
import { isSignedDecimal, splitSerials, useLocations, type StockBalance } from "@/lib/inventory";

import { SourceSelect } from "./parts";

export type DraftLine = {
  key: number;
  variant: string;
  sku: string;
  name: string;
  unit: string;
  quantity: string;
  location: string | null;
  locationLabel: string;
  lotNumber: string;
  serials: string[];
  unitCost: string;
};

let nextKey = 1;

/**
 * Collect document lines in base units. `mode="out"` picks the location (and lot)
 * holding the stock; `mode="in"` picks a receiving location and lets the user type
 * a lot. The backend checks everything again when the document is saved.
 */
export function StockLineEditor({
  idPrefix,
  warehouse,
  mode,
  lines,
  onChange,
  signed = false,
  withCost = false,
}: {
  idPrefix: string;
  warehouse: string;
  mode: "in" | "out";
  lines: DraftLine[];
  onChange: (lines: DraftLine[]) => void;
  signed?: boolean;
  withCost?: boolean;
}) {
  const [item, setItem] = useState<PickedItem | null>(null);
  const [pickerKey, setPickerKey] = useState(0);
  const [source, setSource] = useState<StockBalance | null>(null);
  const [location, setLocation] = useState("");
  const [lot, setLot] = useState("");
  const [serials, setSerials] = useState("");
  const [quantity, setQuantity] = useState("");
  const [unitCost, setUnitCost] = useState("");
  const [problem, setProblem] = useState("");
  const locations = useLocations(mode === "in" ? warehouse : "");
  const tracking = item?.product.tracking ?? "none";

  function add() {
    if (!item) return setProblem("Find an item first.");
    const valid = signed ? isSignedDecimal(quantity) : isDecimal(quantity) && Number(quantity) > 0;
    if (!valid) return setProblem("Enter a quantity with at most 4 decimal places.");
    if (mode === "out" && !source) return setProblem("Choose the location to take it from.");
    if (withCost && unitCost && !isDecimal(unitCost)) return setProblem("Enter the unit cost as a number.");
    const serialList = splitSerials(serials);
    const chosen = locations.data?.find((l) => l.id === location);
    onChange([
      ...lines,
      {
        key: nextKey++,
        variant: item.variant.id,
        sku: item.variant.sku,
        name: item.variant.display_name,
        unit: item.product.base_unit_code,
        quantity: quantity.trim(),
        location: mode === "out" ? (source?.location ?? null) : location || null,
        locationLabel: mode === "out" ? (source?.location_code ?? "") : (chosen?.code ?? "Default"),
        lotNumber: mode === "out" ? (source?.lot_number ?? "") : lot.trim(),
        serials: serialList,
        unitCost: unitCost.trim(),
      },
    ]);
    setProblem("");
    setItem(null);
    setPickerKey((k) => k + 1);
    setSource(null);
    setQuantity("");
    setSerials("");
    setLot("");
    setUnitCost("");
  }

  return (
    <div className="space-y-4">
      {lines.length ? (
        <Table head={["SKU", "Item", "Location", "Lot / serials", "Quantity", ...(withCost ? ["Unit cost"] : []), ""]}>
          {lines.map((l) => (
            <tr key={l.key}>
              <Td className="font-mono text-xs">{l.sku}</Td>
              <Td>{l.name}</Td>
              <Td className="font-mono text-xs">{l.locationLabel}</Td>
              <Td className="text-xs">{[l.lotNumber, l.serials.join(", ")].filter(Boolean).join(" · ") || "—"}</Td>
              <Td>
                {formatQuantity(l.quantity)} <span className="text-xs text-muted">{l.unit}</span>
              </Td>
              {withCost ? <Td>{l.unitCost || "Average"}</Td> : null}
              <Td className="text-right">
                <Button variant="ghost" onClick={() => onChange(lines.filter((x) => x.key !== l.key))} aria-label={`Remove ${l.sku}`}>
                  Remove
                </Button>
              </Td>
            </tr>
          ))}
        </Table>
      ) : null}
      <div className="grid gap-3 rounded-md border border-dashed border-border p-3 lg:grid-cols-2">
        <ItemPicker key={pickerKey} id={`${idPrefix}-item`} onPick={(picked) => { setItem(picked); setSource(null); }} />
        <div className="grid gap-3 sm:grid-cols-2">
          {mode === "out" ? (
            <SourceSelect
              id={`${idPrefix}-source`}
              variant={item?.variant.id ?? ""}
              warehouse={warehouse}
              value={source ? String(source.id) : ""}
              onChange={setSource}
            />
          ) : (
            <Field label="Location" htmlFor={`${idPrefix}-location`}>
              <Select id={`${idPrefix}-location`} value={location} onChange={(e) => setLocation(e.target.value)}>
                <option value="">Default (MAIN)</option>
                {(locations.data ?? []).map((l) => (
                  <option key={l.id} value={l.id}>
                    {l.code}
                  </option>
                ))}
              </Select>
            </Field>
          )}
          <Field label={`Quantity${item ? ` (${item.product.base_unit_code})` : ""}`} htmlFor={`${idPrefix}-qty`} hint={signed ? "Negative to remove stock" : undefined}>
            <Input id={`${idPrefix}-qty`} inputMode="decimal" value={quantity} onChange={(e) => setQuantity(e.target.value)} />
          </Field>
          {mode === "in" && tracking === "lot" ? (
            <Field label="Lot number" htmlFor={`${idPrefix}-lot`}>
              <Input id={`${idPrefix}-lot`} value={lot} onChange={(e) => setLot(e.target.value)} />
            </Field>
          ) : null}
          {tracking === "serial" ? (
            <Field label="Serial numbers" htmlFor={`${idPrefix}-serials`} hint="One per unit, separated by spaces or commas">
              <Input id={`${idPrefix}-serials`} value={serials} onChange={(e) => setSerials(e.target.value)} />
            </Field>
          ) : null}
          {withCost ? (
            <Field label="Unit cost (QAR, optional)" htmlFor={`${idPrefix}-cost`} hint="Empty uses the average cost">
              <Input id={`${idPrefix}-cost`} inputMode="decimal" value={unitCost} onChange={(e) => setUnitCost(e.target.value)} />
            </Field>
          ) : null}
          <div className="flex items-end">
            <Button type="button" variant="secondary" onClick={add}>
              Add line
            </Button>
          </div>
        </div>
        {problem ? (
          <p role="alert" className="text-sm text-danger lg:col-span-2">
            {problem}
          </p>
        ) : null}
      </div>
    </div>
  );
}

/** API payload for a draft line. */
export function lineBody(l: DraftLine, locationKey = "location") {
  return {
    variant: l.variant,
    quantity: l.quantity,
    [locationKey]: l.location,
    lot_number: l.lotNumber,
    serials: l.serials,
    ...(l.unitCost ? { unit_cost: l.unitCost } : {}),
  };
}
