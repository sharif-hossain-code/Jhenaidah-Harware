"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";

import { Pager, usePageInRange } from "@/components/erp/pager";
import { StatusBadge } from "@/components/inventory/parts";
import { Button, Card, EmptyState, ErrorNotice, Field, Input, Loading, PageHeader, Select, Table, Td } from "@/components/ui";
import { api, type Paginated } from "@/lib/api";
import { formatQuantity } from "@/lib/decimal";
import { qatarToday, type Dashboard, type Delivery, type DeliveryRow, type OrderSummary, type PickList } from "@/lib/delivery";
import { canAnywhere, formatDateTime } from "@/lib/permissions";
import { useMe } from "@/lib/session";
import { useUrlPage, useUrlState, useUrlText } from "@/lib/url-state";

const STATUS_ORDER = ["planned", "scheduled", "out_for_delivery", "delivered", "failed"] as const;
const STATUS_TITLES: Record<string, string> = {
  planned: "Planned",
  scheduled: "Scheduled",
  out_for_delivery: "Out for delivery",
  delivered: "Delivered",
  failed: "Failed",
};

function DeliveryTable({ rows, stale }: { rows: DeliveryRow[]; stale?: boolean }) {
  return (
    <Table stale={stale} head={["Delivery", "Status", "Order", "Customer", "Area", "When", "Driver", "Weight"]}>
      {rows.map((d) => (
        <tr key={d.id}>
          <Td className="font-mono text-xs">
            <Link className="text-blue hover:underline" href={`/erp/deliveries/${d.id}`}>
              {d.number}
            </Link>
          </Td>
          <Td>
            <StatusBadge status={d.status} label={d.status_label} />
          </Td>
          <Td className="font-mono text-xs">{d.order_number}</Td>
          <Td>
            <bdi>{d.contact_name}</bdi>
            <span className="block text-xs text-muted">{d.contact_phone}</span>
          </Td>
          <Td>
            <bdi>{d.area || "—"}</bdi>
            {d.zone_code ? <span className="block text-xs text-muted">{d.zone_code}</span> : null}
          </Td>
          <Td className="whitespace-nowrap text-xs">
            {d.scheduled_date ?? "Not scheduled"}
            {d.slot_label ? <span className="block text-muted">{d.slot_label}</span> : null}
          </Td>
          <Td>
            {d.driver_name ?? "—"}
            {d.vehicle_plate ? <span className="block text-xs text-muted">{d.vehicle_plate}</span> : null}
          </Td>
          <Td className="whitespace-nowrap">{formatQuantity(d.weight_kg)} kg</Td>
        </tr>
      ))}
    </Table>
  );
}

function OrdersToDo({
  title,
  orders,
  button,
  pending,
  onClick,
  empty,
}: {
  title: string;
  orders: OrderSummary[];
  button: string | null;
  pending: boolean;
  onClick: (order: OrderSummary) => void;
  empty: string;
}) {
  return (
    <Card title={title}>
      {orders.length === 0 ? (
        <p className="text-sm text-muted">{empty}</p>
      ) : (
        <ul className="divide-y divide-border">
          {orders.map((o) => (
            <li key={o.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
              <span>
                <span className="font-mono text-xs">{o.number}</span> · <bdi>{o.contact_name}</bdi>
                <span className="block text-xs text-muted">
                  <bdi>{o.area || "—"}</bdi> · paid {formatDateTime(o.confirmed_at)}
                </span>
              </span>
              {o.open_pick_list ? (
                <span className="text-xs text-muted">Picking on {o.open_pick_list}</span>
              ) : button ? (
                <Button variant="secondary" disabled={pending} onClick={() => onClick(o)}>
                  {button}
                </Button>
              ) : null}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

export default function DeliveriesPage() {
  const { data: me } = useMe();
  const router = useRouter();
  const client = useQueryClient();
  const [date, setDate] = useUrlState("date", qatarToday());
  const [status, setStatus] = useUrlState("status");
  const [search, setSearch] = useUrlText("q");
  const [page, setPage] = useUrlPage();
  const board = useQuery({
    queryKey: ["delivery-dashboard", date],
    queryFn: () => api<Dashboard>("/delivery-dashboard/", { params: { date } }),
    refetchInterval: 30_000,
  });
  const params: Record<string, string> = { page: String(page) };
  if (status) params.status = status;
  if (search.trim()) params.search = search.trim();
  const list = useQuery({ placeholderData: keepPreviousData,
    queryKey: ["deliveries", params],
    queryFn: () => api<Paginated<DeliveryRow>>("/deliveries/", { params }),
  });
  usePageInRange(list, page, setPage);
  const startPick = useMutation({
    mutationFn: (order: OrderSummary) => api<PickList>("/pick-lists/", { method: "POST", body: { order: order.id } }),
    onSuccess: (p) => {
      void client.invalidateQueries({ queryKey: ["delivery-dashboard"] });
      router.push(`/erp/pick-lists/${p.id}`);
    },
  });
  const plan = useMutation({
    mutationFn: (order: OrderSummary) => api<Delivery>("/deliveries/", { method: "POST", body: { order: order.id } }),
    onSuccess: (d) => {
      void client.invalidateQueries({ queryKey: ["delivery-dashboard"] });
      router.push(`/erp/deliveries/${d.id}`);
    },
  });
  const b = board.data;

  return (
    <>
      <PageHeader
        title="Deliveries"
        description="Paid delivery orders are picked from the stock reserved for them, planned on a delivery, scheduled on a driver and vehicle, then confirmed with proof of delivery. Stock is issued when the customer receives it."
        actions={
          <div className="flex flex-wrap gap-2">
            <Link href="/erp/pick-lists" className="rounded-md border border-border bg-surface px-3.5 py-2 text-sm font-medium hover:bg-background">
              Pick lists
            </Link>
            <Link href="/erp/delivery-report" className="rounded-md border border-border bg-surface px-3.5 py-2 text-sm font-medium hover:bg-background">
              Report
            </Link>
          </div>
        }
      />
      <div className="space-y-4">
        <Card
          title="Day plan"
          actions={
            <label className="flex items-center gap-2 text-sm">
              <span>Date</span>
              <Input type="date" value={date} onChange={(e) => setDate(e.target.value || qatarToday())} aria-label="Plan date" className="w-auto" />
            </label>
          }
        >
          {board.isPending ? (
            <Loading />
          ) : board.error ? (
            <ErrorNotice error={board.error} />
          ) : (
            <div className="space-y-4">
              <dl className="grid grid-cols-2 gap-3 sm:grid-cols-5" data-testid="delivery-counts">
                {STATUS_ORDER.map((s) => (
                  <div key={s} className="rounded-md border border-border p-3">
                    <dt className="text-xs text-muted">{STATUS_TITLES[s]}</dt>
                    <dd className="text-xl font-semibold">{b!.by_status[s] ?? 0}</dd>
                  </div>
                ))}
              </dl>
              {b!.by_driver.length > 0 ? (
                <Table head={["Driver", "Vehicle", "Deliveries", "Out", "Delivered", "Failed", "Load"]}>
                  {b!.by_driver.map((r) => (
                    <tr key={`${r.driver}-${r.vehicle}`}>
                      <Td>{r.driver}</Td>
                      <Td>{r.vehicle ?? "—"}</Td>
                      <Td>{r.total}</Td>
                      <Td>{r.out}</Td>
                      <Td>{r.delivered}</Td>
                      <Td>{r.failed}</Td>
                      <Td>{formatQuantity(r.weight_kg)} kg</Td>
                    </tr>
                  ))}
                </Table>
              ) : (
                <p className="text-sm text-muted">No deliveries scheduled for this date.</p>
              )}
              {b!.partly_delivered_orders > 0 ? (
                <p className="text-sm text-muted">{b!.partly_delivered_orders} orders are partly delivered and still open.</p>
              ) : null}
            </div>
          )}
        </Card>
        {startPick.error || plan.error ? <ErrorNotice error={startPick.error ?? plan.error} /> : null}
        {b ? (
          <div className="grid grid-cols-[minmax(0,1fr)] gap-4 lg:grid-cols-2">
            <OrdersToDo
              title="Orders to pick"
              orders={b.orders_to_pick}
              button={canAnywhere(me, "deliveries.pick") ? "Create pick list" : null}
              pending={startPick.isPending}
              onClick={(o) => startPick.mutate(o)}
              empty="Nothing waiting to be picked."
            />
            <OrdersToDo
              title="Picked, ready to plan"
              orders={b.orders_to_plan}
              button={canAnywhere(me, "deliveries.dispatch") ? "Plan delivery" : null}
              pending={plan.isPending}
              onClick={(o) => plan.mutate(o)}
              empty="No picked goods waiting for a delivery."
            />
          </div>
        ) : null}
        {b && b.unscheduled.length > 0 ? (
          <Card title="Planned, not yet scheduled">
            <DeliveryTable rows={b.unscheduled} />
          </Card>
        ) : null}
        {b && b.to_reschedule.length > 0 ? (
          <Card title="Failed, to reschedule">
            <DeliveryTable rows={b.to_reschedule} />
          </Card>
        ) : null}
        <Card title="All deliveries">
          <div className="mb-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-3 lg:items-end">
            <Field label="Status" htmlFor="dl-status">
              <Select
                id="dl-status"
                value={status}
                onChange={(e) => {
                  setStatus(e.target.value);
                  setPage(1);
                }}
              >
                <option value="">Any status</option>
                {[...STATUS_ORDER, "cancelled"].map((s) => (
                  <option key={s} value={s}>
                    {STATUS_TITLES[s] ?? "Cancelled"}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Delivery, order or customer" htmlFor="dl-search">
              <Input
                id="dl-search"
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setPage(1);
                }}
              />
            </Field>
          </div>
          {list.isPending ? (
            <Loading />
          ) : list.error ? (
            <ErrorNotice error={list.error} />
          ) : list.data.results.length === 0 ? (
            <EmptyState>No deliveries match.</EmptyState>
          ) : (
            <>
              <DeliveryTable rows={list.data.results} stale={list.isPlaceholderData} />
              <Pager page={page} count={list.data.count} onChange={setPage} />
            </>
          )}
        </Card>
      </div>
    </>
  );
}
