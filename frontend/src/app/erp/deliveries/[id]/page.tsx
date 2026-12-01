"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useParams } from "next/navigation";
import { useRef, useState, type ReactNode } from "react";

import { SignaturePad, type SignaturePadHandle } from "@/components/delivery/signature-pad";
import { BackLink, Facts, StatusBadge } from "@/components/inventory/parts";
import { Button, Card, ErrorNotice, Field, Input, Loading, PageHeader, Select, Table, Td } from "@/components/ui";
import { api } from "@/lib/api";
import { formatQuantity, isDecimal } from "@/lib/decimal";
import { FAILURE_REASONS, SLOTS, deliveryActions, qatarToday, type Delivery } from "@/lib/delivery";
import { canAnywhere, formatDateTime } from "@/lib/permissions";
import { useMe } from "@/lib/session";

type Crew = {
  drivers: { id: string; name: string; phone: string }[];
  vehicles: { id: string; plate_number: string; kind_label: string; capacity_kg: string; booked_kg: string }[];
};

function ScheduleForm({ d, pending, onSubmit, onCancel }: { d: Delivery; pending: boolean; onSubmit: (body: unknown) => void; onCancel: () => void }) {
  const [date, setDate] = useState(d.scheduled_date ?? qatarToday());
  const [slot, setSlot] = useState(d.slot || "morning");
  const [driver, setDriver] = useState(d.driver ?? "");
  const [vehicle, setVehicle] = useState(d.vehicle ?? "");
  const crew = useQuery({
    queryKey: ["delivery-crew", d.id, date, slot],
    queryFn: () => api<Crew>(`/deliveries/${d.id}/crew/`, { params: { date, slot } }),
  });
  return (
    <form
      className="space-y-3"
      onSubmit={(e) => {
        e.preventDefault();
        onSubmit({ scheduled_date: date, slot, driver, vehicle });
      }}
    >
      <Field label="Date" htmlFor="sch-date">
        <Input id="sch-date" type="date" min={qatarToday()} value={date} onChange={(e) => setDate(e.target.value)} required />
      </Field>
      <Field label="Time slot" htmlFor="sch-slot">
        <Select id="sch-slot" value={slot} onChange={(e) => setSlot(e.target.value)}>
          {SLOTS.map(([v, label]) => (
            <option key={v} value={v}>
              {label}
            </option>
          ))}
        </Select>
      </Field>
      {crew.error ? <ErrorNotice error={crew.error} /> : null}
      <Field label="Driver" htmlFor="sch-driver">
        <Select id="sch-driver" value={driver} onChange={(e) => setDriver(e.target.value)} required>
          <option value="">Choose…</option>
          {(crew.data?.drivers ?? []).map((x) => (
            <option key={x.id} value={x.id}>
              {x.name} · {x.phone}
            </option>
          ))}
        </Select>
      </Field>
      <Field label="Vehicle" htmlFor="sch-vehicle" hint={`This delivery weighs ${formatQuantity(d.weight_kg)} kg.`}>
        <Select id="sch-vehicle" value={vehicle} onChange={(e) => setVehicle(e.target.value)} required>
          <option value="">Choose…</option>
          {(crew.data?.vehicles ?? []).map((v) => (
            <option key={v.id} value={v.id}>
              {v.plate_number} · {v.kind_label} · {formatQuantity(v.booked_kg)} of {formatQuantity(v.capacity_kg)} kg booked
            </option>
          ))}
        </Select>
      </Field>
      <div className="flex gap-2">
        <Button type="submit" disabled={pending || !driver || !vehicle}>
          {d.status === "failed" ? "Reschedule" : "Save schedule"}
        </Button>
        <Button type="button" variant="secondary" onClick={onCancel}>
          Back
        </Button>
      </div>
    </form>
  );
}

function CompleteForm({ d, pending, onSubmit, onCancel }: { d: Delivery; pending: boolean; onSubmit: (body: FormData) => void; onCancel: () => void }) {
  const [recipient, setRecipient] = useState("");
  const [note, setNote] = useState("");
  const [signed, setSigned] = useState(false);
  const [photo, setPhoto] = useState<File | null>(null);
  const [accepted, setAccepted] = useState<Record<string, string>>(() => Object.fromEntries(d.lines.map((l) => [l.id, l.quantity])));
  const [position, setPosition] = useState<{ lat: string; lng: string } | null>(null);
  const [problem, setProblem] = useState("");
  const pad = useRef<SignaturePadHandle>(null);
  const badQuantity = d.lines.some((l) => !isDecimal(accepted[l.id] ?? "") || Number(accepted[l.id]) > Number(l.quantity));

  return (
    <form
      className="space-y-3"
      onSubmit={async (e) => {
        e.preventDefault();
        const signature = await pad.current?.toBlob();
        if (!signature && !photo) {
          setProblem("Add the recipient's signature or a photo.");
          return;
        }
        const body = new FormData();
        body.set("recipient_name", recipient.trim());
        if (note.trim()) body.set("note", note.trim());
        if (signature) body.set("signature", signature, "signature.png");
        if (photo) body.set("photo", photo, photo.name);
        if (position) {
          body.set("latitude", position.lat);
          body.set("longitude", position.lng);
        }
        body.set("delivered", JSON.stringify(accepted));
        onSubmit(body);
      }}
    >
      <Field label="Received by" htmlFor="pod-name">
        <Input id="pod-name" value={recipient} maxLength={100} onChange={(e) => setRecipient(e.target.value)} required />
      </Field>
      <SignaturePad ref={pad} label="Recipient signature" onChange={setSigned} />
      {signed ? (
        <Button type="button" variant="secondary" onClick={() => pad.current?.clear()}>
          Clear signature
        </Button>
      ) : null}
      <Field label="Photo of the delivered goods (optional if signed)" htmlFor="pod-photo" hint="PNG or JPEG, up to 5 MB.">
        <Input id="pod-photo" type="file" accept="image/png,image/jpeg" capture="environment" onChange={(e) => setPhoto(e.target.files?.[0] ?? null)} />
      </Field>
      <fieldset className="space-y-2">
        <legend className="text-sm font-medium">Accepted quantities</legend>
        {d.lines.map((l) => (
          <Field key={l.id} label={`${l.name} (sent ${formatQuantity(l.quantity)} ${l.base_unit})`} htmlFor={`acc-${l.id}`}>
            <Input id={`acc-${l.id}`} inputMode="decimal" value={accepted[l.id] ?? ""} onChange={(e) => setAccepted({ ...accepted, [l.id]: e.target.value })} />
          </Field>
        ))}
        <p className="text-xs text-muted">Goods not accepted come back to the warehouse and can go on another delivery.</p>
      </fieldset>
      <Field label="Note" htmlFor="pod-note">
        <Input id="pod-note" value={note} maxLength={300} onChange={(e) => setNote(e.target.value)} />
      </Field>
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <Button
          type="button"
          variant="secondary"
          onClick={() =>
            navigator.geolocation?.getCurrentPosition(
              (p) => setPosition({ lat: p.coords.latitude.toFixed(6), lng: p.coords.longitude.toFixed(6) }),
              () => setProblem("The location could not be read. You can confirm without it."),
            )
          }
        >
          Add my location
        </Button>
        {position ? (
          <span className="text-muted">
            {position.lat}, {position.lng}
          </span>
        ) : null}
      </div>
      {problem ? (
        <p className="text-sm text-danger" role="alert">
          {problem}
        </p>
      ) : null}
      <div className="flex gap-2">
        <Button type="submit" disabled={pending || !recipient.trim() || badQuantity}>
          Confirm delivery
        </Button>
        <Button type="button" variant="secondary" onClick={onCancel}>
          Back
        </Button>
      </div>
    </form>
  );
}

function FailForm({ pending, onSubmit, onCancel }: { pending: boolean; onSubmit: (body: unknown) => void; onCancel: () => void }) {
  const [reason, setReason] = useState("");
  const [note, setNote] = useState("");
  return (
    <form
      className="space-y-3"
      onSubmit={(e) => {
        e.preventDefault();
        onSubmit({ reason, note: note.trim() });
      }}
    >
      <Field label="Why could it not be delivered?" htmlFor="fail-reason">
        <Select id="fail-reason" value={reason} onChange={(e) => setReason(e.target.value)} required>
          <option value="">Choose…</option>
          {FAILURE_REASONS.map(([v, label]) => (
            <option key={v} value={v}>
              {label}
            </option>
          ))}
        </Select>
      </Field>
      <Field label="What happened" htmlFor="fail-note">
        <Input id="fail-note" value={note} maxLength={300} onChange={(e) => setNote(e.target.value)} required={reason === "other"} />
      </Field>
      <div className="flex gap-2">
        <Button type="submit" variant="danger" disabled={pending || !reason}>
          Record failed delivery
        </Button>
        <Button type="button" variant="secondary" onClick={onCancel}>
          Back
        </Button>
      </div>
    </form>
  );
}

function CancelForm({ pending, onSubmit, onCancel }: { pending: boolean; onSubmit: (body: unknown) => void; onCancel: () => void }) {
  const [reason, setReason] = useState("");
  return (
    <form
      className="space-y-3"
      onSubmit={(e) => {
        e.preventDefault();
        if (reason.trim()) onSubmit({ reason: reason.trim() });
      }}
    >
      <Field label="Reason for cancelling" htmlFor="dl-cancel">
        <Input id="dl-cancel" value={reason} maxLength={200} onChange={(e) => setReason(e.target.value)} required />
      </Field>
      <p className="text-xs text-muted">The goods stay picked and reserved for the order.</p>
      <div className="flex gap-2">
        <Button type="submit" variant="danger" disabled={pending || !reason.trim()}>
          Cancel delivery
        </Button>
        <Button type="button" variant="secondary" onClick={onCancel}>
          Back
        </Button>
      </div>
    </form>
  );
}

export default function DeliveryPage() {
  const { id } = useParams<{ id: string }>();
  const { data: me } = useMe();
  const client = useQueryClient();
  const delivery = useQuery({ queryKey: ["deliveries", id], queryFn: () => api<Delivery>(`/deliveries/${id}/`) });
  const [mode, setMode] = useState<"schedule" | "complete" | "fail" | "cancel" | null>(null);
  const act = useMutation({
    mutationFn: ({ path, body }: { path: string; body?: unknown }) => api<Delivery>(`/deliveries/${id}/${path}/`, { method: "POST", body }),
    onSuccess: (data) => {
      client.setQueryData(["deliveries", id], data);
      void client.invalidateQueries({ queryKey: ["deliveries"], exact: false });
      void client.invalidateQueries({ queryKey: ["delivery-dashboard"] });
      void client.invalidateQueries({ queryKey: ["my-deliveries"] });
      setMode(null);
    },
  });

  if (delivery.isPending) return <Loading />;
  if (delivery.error) return <ErrorNotice error={delivery.error} />;
  const d = delivery.data;
  const allowed = deliveryActions(d.status);
  // UI hints only: the server checks the warehouse, the branch and the assigned driver.
  const dispatcher = canAnywhere(me, "deliveries.dispatch");
  const deliverer = canAnywhere(me, "deliveries.deliver");
  const address = Object.values(d.delivery_address ?? {}).filter(Boolean).join(", ");
  const done = (path: string) => (body?: unknown) => act.mutate({ path, body });

  return (
    <>
      <BackLink href={dispatcher || canAnywhere(me, "deliveries.view") ? "/erp/deliveries" : "/erp/my-deliveries"}>Deliveries</BackLink>
      <PageHeader title={`Delivery ${d.number}`} actions={<StatusBadge main status={d.status} label={d.status_label} />} />
      <div className="grid grid-cols-[minmax(0,1fr)] gap-4 xl:grid-cols-[minmax(0,1fr)_24rem]">
        <div className="space-y-4">
          <Card>
            <Facts
              items={[
                ["Order", d.order_number],
                [
                  "Customer",
                  <span key="c">
                    <bdi>{d.contact_name}</bdi> ·{" "}
                    <a className="text-blue hover:underline" href={`tel:${d.contact_phone.replace(/\s/g, "")}`}>
                      <bdi>{d.contact_phone}</bdi>
                    </a>
                  </span>,
                ],
                ["Address", <bdi key="a">{address || "—"}</bdi>],
                ...(d.order_note ? ([["Note", <bdi key="n">{d.order_note}</bdi>]] as [string, ReactNode][]) : []),
                ["Zone", d.zone_code ?? "—"],
                ["From", d.warehouse_code],
                ["When", d.scheduled_date ? `${d.scheduled_date}, ${d.slot_label}` : "Not scheduled"],
                ["Driver", d.driver_name ? `${d.driver_name} · ${d.driver_phone ?? ""}` : "—"],
                ["Vehicle", d.vehicle_plate ?? "—"],
                ["Weight", `${formatQuantity(d.weight_kg)} kg`],
                ["Times sent out", String(d.attempts)],
                ...(d.status === "failed" ? ([["Failed", `${d.failure_reason_label}${d.failure_note ? `: ${d.failure_note}` : ""}`]] as [string, string][]) : []),
                ...(d.cancel_reason ? ([["Cancelled", d.cancel_reason]] as [string, string][]) : []),
              ]}
            />
          </Card>
          <Card title="Goods">
            <Table head={["SKU", "Item", "Sent", "Delivered"]}>
              {d.lines.map((l) => (
                <tr key={l.id}>
                  <Td className="font-mono text-xs">{l.sku}</Td>
                  <Td>{l.name}</Td>
                  <Td>
                    {formatQuantity(l.quantity)} {l.base_unit}
                  </Td>
                  <Td>{d.status === "delivered" ? `${formatQuantity(l.delivered_quantity)} ${l.base_unit}` : "—"}</Td>
                </tr>
              ))}
            </Table>
          </Card>
          {d.proof ? (
            <Card title="Proof of delivery">
              <div className="space-y-3 text-sm" data-testid="proof">
                <p>
                  Received by <strong><bdi>{d.proof.recipient_name}</bdi></strong> on {formatDateTime(d.proof.recorded_at)}
                  {d.proof.recorded_by ? `, recorded by ${d.proof.recorded_by}` : ""}.
                </p>
                {d.proof.note ? <p><bdi>{d.proof.note}</bdi></p> : null}
                {d.proof.latitude && d.proof.longitude ? (
                  <p className="text-muted">
                    Location {d.proof.latitude}, {d.proof.longitude}
                  </p>
                ) : null}
                <div className="flex flex-wrap gap-4">
                  {d.proof.signature_url ? (
                    // eslint-disable-next-line @next/next/no-img-element -- streamed by a permission-checked API view
                    <img src={d.proof.signature_url} alt="Recipient signature" className="h-32 rounded border border-border bg-white" />
                  ) : null}
                  {d.proof.photo_url ? (
                    // eslint-disable-next-line @next/next/no-img-element -- streamed by a permission-checked API view
                    <img src={d.proof.photo_url} alt="Delivered goods" className="h-32 rounded border border-border" />
                  ) : null}
                </div>
              </div>
            </Card>
          ) : null}
          <Card title="History">
            <ol className="space-y-2 text-sm">
              {d.events.map((e, i) => (
                <li key={i} className="flex flex-wrap gap-x-2">
                  <span className="whitespace-nowrap text-xs text-muted">{formatDateTime(e.at)}</span>
                  <StatusBadge status={e.status} label={e.status_label} />
                  <span>
                    {e.note}
                    {e.user ? <span className="text-muted"> · {e.user}</span> : null}
                  </span>
                </li>
              ))}
            </ol>
          </Card>
        </div>
        <Card title="Actions">
          <div className="space-y-3">
            {act.error ? <ErrorNotice error={act.error} /> : null}
            {mode === "schedule" ? (
              <ScheduleForm d={d} pending={act.isPending} onSubmit={done("schedule")} onCancel={() => setMode(null)} />
            ) : mode === "complete" ? (
              <CompleteForm d={d} pending={act.isPending} onSubmit={done("complete")} onCancel={() => setMode(null)} />
            ) : mode === "fail" ? (
              <FailForm pending={act.isPending} onSubmit={done("fail")} onCancel={() => setMode(null)} />
            ) : mode === "cancel" ? (
              <CancelForm pending={act.isPending} onSubmit={done("cancel")} onCancel={() => setMode(null)} />
            ) : (
              <div className="flex flex-col gap-2">
                {allowed.schedule && dispatcher ? (
                  <Button onClick={() => setMode("schedule")}>{d.status === "failed" ? "Reschedule" : d.status === "scheduled" ? "Change schedule" : "Schedule and assign"}</Button>
                ) : null}
                {allowed.dispatch && (dispatcher || deliverer) ? (
                  <Button disabled={act.isPending} onClick={() => act.mutate({ path: "dispatch" })}>
                    Dispatch (out for delivery)
                  </Button>
                ) : null}
                {allowed.complete && deliverer ? <Button onClick={() => setMode("complete")}>Confirm delivery</Button> : null}
                {allowed.fail && deliverer ? (
                  <Button variant="secondary" onClick={() => setMode("fail")}>
                    Could not deliver
                  </Button>
                ) : null}
                {allowed.cancel && dispatcher ? (
                  <Button variant="secondary" onClick={() => setMode("cancel")}>
                    Cancel delivery
                  </Button>
                ) : null}
                {!Object.values(allowed).some(Boolean) ? <p className="text-sm text-muted">Nothing to do for this delivery.</p> : null}
              </div>
            )}
          </div>
        </Card>
      </div>
    </>
  );
}
