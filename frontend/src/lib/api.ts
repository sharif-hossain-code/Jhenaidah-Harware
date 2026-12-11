/**
 * Browser-side API client. Calls go to the same-origin `/api/v1` proxy.
 * The backend is the authority on every permission and business rule; this
 * client only transports requests and normalises errors.
 */

export type ApiErrorBody = {
  code: string;
  message: string;
  details: unknown;
  request_id?: string | null;
};

export class ApiError extends Error {
  constructor(
    public status: number,
    public body: ApiErrorBody,
  ) {
    super(body.message);
    this.name = "ApiError";
  }

  /** Field errors from a 400 response, flattened to one message per field. */
  fieldErrors(): Record<string, string> {
    const details = this.body.details;
    if (!details || typeof details !== "object" || Array.isArray(details)) return {};
    const result: Record<string, string> = {};
    for (const [field, value] of Object.entries(details as Record<string, unknown>)) {
      result[field] = Array.isArray(value) ? String(value[0]) : String(value);
    }
    return result;
  }

  /** A single human-readable message, including the first field error. */
  describe(): string {
    const fields = Object.entries(this.fieldErrors());
    if (this.status === 400 && fields.length > 0) {
      const [field, message] = fields[0];
      return field === "non_field_errors" ? message : `${field}: ${message}`;
    }
    return this.body.message;
  }
}

export type Paginated<T> = { count: number; next: string | null; previous: string | null; results: T[] };

export function readCookie(name: string): string | null {
  if (typeof document === "undefined") return null;
  const match = document.cookie.split("; ").find((row) => row.startsWith(`${name}=`));
  return match ? decodeURIComponent(match.split("=")[1]) : null;
}

let csrfReady: Promise<void> | null = null;

async function ensureCsrfCookie(): Promise<void> {
  if (readCookie("csrftoken")) return;
  csrfReady ??= fetch("/api/v1/auth/csrf/", { credentials: "same-origin" }).then(() => undefined);
  await csrfReady;
  csrfReady = null;
}

export async function api<T>(
  path: string,
  options: { method?: string; body?: unknown; params?: Record<string, string | undefined>; signal?: AbortSignal } = {},
): Promise<T> {
  const method = (options.method ?? "GET").toUpperCase();
  const query = options.params
    ? new URLSearchParams(
        Object.entries(options.params).filter((e): e is [string, string] => Boolean(e[1])),
      ).toString()
    : "";
  const url = `/api/v1${path}${query ? `?${query}` : ""}`;
  const headers: Record<string, string> = { Accept: "application/json" };
  if (method !== "GET") {
    await ensureCsrfCookie();
    headers["X-CSRFToken"] = readCookie("csrftoken") ?? "";
  }
  const isForm = typeof FormData !== "undefined" && options.body instanceof FormData;
  // For FormData the browser sets the multipart boundary itself.
  if (options.body !== undefined && !isForm) headers["Content-Type"] = "application/json";

  const response = await fetch(url, {
    method,
    headers,
    credentials: "same-origin",
    // Lets TanStack Query cancel a request the user has typed past.
    signal: options.signal,
    body: isForm ? (options.body as FormData) : options.body !== undefined ? JSON.stringify(options.body) : undefined,
  });
  if (response.status === 204 || response.status === 202) return undefined as T;
  const data: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const error =
      data && typeof data === "object" && "error" in data
        ? (data as { error: ApiErrorBody }).error
        : { code: "http_error", message: `Request failed (HTTP ${response.status}).`, details: null };
    throw new ApiError(response.status, error);
  }
  return data as T;
}
