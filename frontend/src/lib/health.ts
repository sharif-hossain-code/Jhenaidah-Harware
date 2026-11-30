export type DependencyCheck = {
  status: "ok" | "error";
  latency_ms: number;
  error?: string;
};

export type ReadinessPayload = {
  status: "ok" | "degraded";
  service: string;
  checks: Record<string, DependencyCheck>;
  time_zone: string;
  currency: string;
};

export type ReadinessResult =
  | { kind: "ok" | "degraded"; httpStatus: number; requestId: string | null; payload: ReadinessPayload }
  | { kind: "unreachable"; error: string };

function isReadinessPayload(value: unknown): value is ReadinessPayload {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    (v.status === "ok" || v.status === "degraded") &&
    typeof v.service === "string" &&
    typeof v.checks === "object" &&
    v.checks !== null
  );
}

/** Interpret a response from `GET /api/v1/health/ready/`. Pure, so it is unit tested. */
export function interpretReadiness(
  httpStatus: number,
  body: unknown,
  requestId: string | null,
): ReadinessResult {
  if (!isReadinessPayload(body)) {
    return { kind: "unreachable", error: `Unexpected response from API (HTTP ${httpStatus}).` };
  }
  const kind = httpStatus === 200 && body.status === "ok" ? "ok" : "degraded";
  return { kind, httpStatus, requestId, payload: body };
}

export async function fetchReadiness(baseUrl: string, timeoutMs = 3000): Promise<ReadinessResult> {
  try {
    const response = await fetch(`${baseUrl}/api/v1/health/ready/`, {
      cache: "no-store",
      signal: AbortSignal.timeout(timeoutMs),
      headers: { Accept: "application/json" },
    });
    const body: unknown = await response.json().catch(() => null);
    return interpretReadiness(response.status, body, response.headers.get("X-Request-ID"));
  } catch (error) {
    const reason = error instanceof Error ? error.name : "UnknownError";
    return { kind: "unreachable", error: `API could not be reached (${reason}).` };
  }
}
