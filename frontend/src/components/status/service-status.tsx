import type { ReadinessResult } from "@/lib/health";

const LABELS: Record<string, string> = {
  database: "PostgreSQL",
  redis: "Redis",
};

function Pill({ ok, children }: { ok: boolean; children: React.ReactNode }) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-sm font-medium ${
        ok ? "bg-success/10 text-success" : "bg-danger/10 text-danger"
      }`}
    >
      <span aria-hidden="true" className={`size-2 rounded-full ${ok ? "bg-success" : "bg-danger"}`} />
      {children}
    </span>
  );
}

export function ServiceStatus({ result }: { result: ReadinessResult }) {
  if (result.kind === "unreachable") {
    return (
      <section aria-labelledby="api-status" className="rounded-lg bg-surface p-6 shadow-sm">
        <div className="flex items-center justify-between gap-4">
          <h2 id="api-status" className="text-lg font-semibold">
            Django API
          </h2>
          <Pill ok={false}>Unreachable</Pill>
        </div>
        <p className="mt-3 text-muted">{result.error}</p>
      </section>
    );
  }

  const { payload, requestId } = result;
  return (
    <section aria-labelledby="api-status" className="rounded-lg bg-surface p-6 shadow-sm">
      <div className="flex items-center justify-between gap-4">
        <h2 id="api-status" className="text-lg font-semibold">
          Django API
        </h2>
        <Pill ok={result.kind === "ok"}>{result.kind === "ok" ? "Operational" : "Degraded"}</Pill>
      </div>
      <ul className="mt-4 divide-y divide-background">
        {Object.entries(payload.checks).map(([name, check]) => (
          <li key={name} className="flex items-center justify-between py-3">
            <span>{LABELS[name] ?? name}</span>
            <span className="flex items-center gap-3">
              <span className="text-sm tabular-nums text-muted">{check.latency_ms} ms</span>
              <Pill ok={check.status === "ok"}>{check.status === "ok" ? "OK" : "Error"}</Pill>
            </span>
          </li>
        ))}
      </ul>
      <dl className="mt-4 grid grid-cols-2 gap-2 text-sm text-muted">
        <dt>Business time zone</dt>
        <dd className="text-right text-foreground">{payload.time_zone}</dd>
        <dt>Currency</dt>
        <dd className="text-right text-foreground">{payload.currency}</dd>
        {requestId ? (
          <>
            <dt>Request ID</dt>
            <dd className="truncate text-right font-mono text-xs text-foreground">{requestId}</dd>
          </>
        ) : null}
      </dl>
    </section>
  );
}
