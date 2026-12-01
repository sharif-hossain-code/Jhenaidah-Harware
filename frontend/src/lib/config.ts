/**
 * Base URL used by server components to reach the Django API.
 *
 * Inside Docker Compose the frontend talks to the backend over the internal
 * network (`API_INTERNAL_URL=http://backend:8000`). The browser-facing URL is
 * `NEXT_PUBLIC_API_BASE_URL`.
 */
export function getServerApiBaseUrl(): string {
  const url =
    process.env.API_INTERNAL_URL ?? process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";
  return url.replace(/\/+$/, "");
}
