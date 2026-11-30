"use client";

import { useMutation } from "@tanstack/react-query";
import { useState } from "react";

import { Button, ErrorNotice, Field, Input } from "@/components/ui";
import { api } from "@/lib/api";
import type { ProductDetail, Variant } from "@/lib/types";

export type PickedItem = {
  variant: Variant;
  product: ProductDetail;
  /** The base unit first, then active sellable pack units. */
  units: { id: string; code: string; factor: string }[];
  /** The unit of a scanned pack barcode, if any. */
  scannedUnitId: string | null;
};

/** Find an item by scanning a barcode or typing a SKU. The backend does the lookup. */
export function ItemPicker({ id, onPick }: { id: string; onPick: (item: PickedItem | null) => void }) {
  const [code, setCode] = useState("");
  const [picked, setPicked] = useState<PickedItem | null>(null);
  const lookup = useMutation({
    mutationFn: async (value: string): Promise<PickedItem> => {
      const variant = await api<Variant>("/variants/lookup/", { params: { code: value } });
      const product = await api<ProductDetail>(`/products/${variant.product}/`);
      const units = [
        { id: product.base_unit, code: product.base_unit_code, factor: "1" },
        ...product.conversions
          .filter((c) => c.is_active && c.can_sell)
          .map((c) => ({ id: c.unit, code: c.unit_code, factor: c.factor })),
      ];
      const scanned = units.find((u) => u.code === variant.scanned_unit);
      return { variant, product, units, scannedUnitId: scanned?.id ?? null };
    },
    onSuccess: (item) => {
      setPicked(item);
      onPick(item);
    },
    onError: () => {
      setPicked(null);
      onPick(null);
    },
  });

  return (
    <div className="space-y-2">
      <div className="flex items-end gap-2">
        <div className="flex-1">
          <Field label="Item (barcode or SKU)" htmlFor={id}>
            <Input
              id={id}
              className="font-mono"
              value={code}
              autoComplete="off"
              onChange={(e) => setCode(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  if (code.trim()) lookup.mutate(code.trim());
                }
              }}
            />
          </Field>
        </div>
        <Button type="button" variant="secondary" disabled={!code.trim() || lookup.isPending} onClick={() => lookup.mutate(code.trim())}>
          Find
        </Button>
      </div>
      <ErrorNotice error={lookup.error} />
      {picked ? (
        <p className="text-sm">
          <span className="font-medium">{picked.variant.display_name}</span>{" "}
          <span className="font-mono text-xs text-muted">{picked.variant.sku}</span>
        </p>
      ) : null}
    </div>
  );
}
