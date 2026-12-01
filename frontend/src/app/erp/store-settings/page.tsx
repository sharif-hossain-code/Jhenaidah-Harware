"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState, type FormEvent } from "react";

import { Button, Card, ErrorNotice, Field, Input, Loading, PageHeader, Select } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { useBranches } from "@/lib/catalog";
import { useWarehouses } from "@/lib/inventory";
import type { StoreSettings } from "@/lib/online-orders";

const EMPTY: StoreSettings = {
  is_open: false,
  pricing_branch: "",
  delivery_warehouse: null,
  pickup_warehouses: [],
  delivery_fee: "0.00",
  free_delivery_over: null,
  allow_guest_checkout: true,
  payment_timeout_minutes: 30,
  contact_phone: "",
  contact_email: "",
};

function SettingsForm({ initial }: { initial: StoreSettings }) {
  const client = useQueryClient();
  const branches = useBranches();
  const warehouses = useWarehouses();
  const [s, setS] = useState<StoreSettings>(initial);
  const [saved, setSaved] = useState(false);
  const save = useMutation({
    mutationFn: (body: StoreSettings) => api<StoreSettings>("/store-settings/", { method: "PUT", body }),
    onSuccess: (data) => {
      client.setQueryData(["store-settings"], data);
      void client.invalidateQueries({ queryKey: ["shop"] });
      setSaved(true);
    },
  });
  const errors = save.error instanceof ApiError ? save.error.fieldErrors() : {};
  const set = <K extends keyof StoreSettings>(k: K, v: StoreSettings[K]) => {
    setS((cur) => ({ ...cur, [k]: v }));
    setSaved(false);
  };
  function submit(e: FormEvent) {
    e.preventDefault();
    save.mutate({ ...s, free_delivery_over: s.free_delivery_over?.trim() ? s.free_delivery_over : null });
  }

  return (
    <form onSubmit={submit} className="grid grid-cols-[minmax(0,1fr)] gap-4 lg:grid-cols-2">
      <Card title="Store">
        <div className="space-y-4">
          <label className="flex items-center gap-2 text-sm font-medium">
            <input type="checkbox" checked={s.is_open} onChange={(e) => set("is_open", e.target.checked)} />
            The online store is open for orders
          </label>
          <Field label="Prices from branch" htmlFor="ss-branch" error={errors.pricing_branch} hint="Online prices use this branch's price lists and retail prices.">
            <Select id="ss-branch" value={s.pricing_branch} onChange={(e) => set("pricing_branch", e.target.value)}>
              <option value="">Choose a branch</option>
              {(branches.data ?? []).map((b) => (
                <option key={b.id} value={b.id}>
                  {b.code} · {b.name}
                </option>
              ))}
            </Select>
          </Field>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={s.allow_guest_checkout} onChange={(e) => set("allow_guest_checkout", e.target.checked)} />
            Customers may order without an account
          </label>
          <Field label="Minutes to pay before an order expires" htmlFor="ss-timeout" error={errors.payment_timeout_minutes}>
            <Input
              id="ss-timeout"
              type="number"
              min={5}
              max={1440}
              value={s.payment_timeout_minutes}
              onChange={(e) => set("payment_timeout_minutes", Number(e.target.value))}
            />
          </Field>
          <Field label="Contact phone" htmlFor="ss-phone" error={errors.contact_phone}>
            <Input id="ss-phone" value={s.contact_phone} onChange={(e) => set("contact_phone", e.target.value)} />
          </Field>
          <Field label="Contact email" htmlFor="ss-email" error={errors.contact_email}>
            <Input id="ss-email" type="email" value={s.contact_email} onChange={(e) => set("contact_email", e.target.value)} />
          </Field>
        </div>
      </Card>
      <Card title="Delivery and pickup">
        <div className="space-y-4">
          <Field label="Deliver from warehouse" htmlFor="ss-delivery" error={errors.delivery_warehouse} hint="Leave empty to offer pickup only.">
            <Select id="ss-delivery" value={s.delivery_warehouse ?? ""} onChange={(e) => set("delivery_warehouse", e.target.value || null)}>
              <option value="">No delivery</option>
              {(warehouses.data ?? []).map((w) => (
                <option key={w.id} value={w.id}>
                  {w.code} · {w.name}
                </option>
              ))}
            </Select>
          </Field>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Delivery fee" htmlFor="ss-fee" error={errors.delivery_fee}>
              <Input id="ss-fee" inputMode="decimal" value={s.delivery_fee} onChange={(e) => set("delivery_fee", e.target.value)} />
            </Field>
            <Field label="Free delivery over" htmlFor="ss-free" error={errors.free_delivery_over} hint="Empty: always charge the fee.">
              <Input id="ss-free" inputMode="decimal" value={s.free_delivery_over ?? ""} onChange={(e) => set("free_delivery_over", e.target.value)} />
            </Field>
          </div>
          <fieldset className="space-y-2">
            <legend className="text-sm font-medium">Pickup points</legend>
            {(warehouses.data ?? []).map((w) => (
              <label key={w.id} className="flex items-center gap-2 text-sm">
                <input
                  type="checkbox"
                  checked={s.pickup_warehouses.includes(w.id)}
                  onChange={(e) =>
                    set("pickup_warehouses", e.target.checked ? [...s.pickup_warehouses, w.id] : s.pickup_warehouses.filter((x) => x !== w.id))
                  }
                />
                {w.code} · {w.name}
              </label>
            ))}
            {errors.pickup_warehouses ? <p className="text-sm text-danger">{errors.pickup_warehouses}</p> : null}
          </fieldset>
        </div>
      </Card>
      <div className="flex items-center gap-3 lg:col-span-2">
        <Button type="submit" disabled={save.isPending}>
          Save store settings
        </Button>
        {saved ? (
          <p role="status" className="text-sm text-success">
            Saved.
          </p>
        ) : null}
        {save.error && !(save.error instanceof ApiError && save.error.status === 400) ? <ErrorNotice error={save.error} /> : null}
      </div>
    </form>
  );
}

export default function StoreSettingsPage() {
  const settings = useQuery({
    queryKey: ["store-settings"],
    // 404 means the store is not set up yet: start from an empty form.
    queryFn: () =>
      api<StoreSettings>("/store-settings/").catch((err: unknown) => {
        if (err instanceof ApiError && err.status === 404) return null;
        throw err;
      }),
  });
  return (
    <>
      <PageHeader
        title="Store settings"
        description="How the online store prices, fulfils and takes payment for orders. Choose which products are sold online on each product's page."
        actions={
          <Link href="/en" className="text-sm text-blue hover:underline">
            Open the store
          </Link>
        }
      />
      {settings.isPending ? (
        <Loading />
      ) : settings.error ? (
        <ErrorNotice error={settings.error} />
      ) : (
        <SettingsForm initial={settings.data ?? EMPTY} />
      )}
    </>
  );
}
