/**
 * Single source of truth for Mia frontend ↔ FastAPI base URL resolution.
 *
 * Env (any one; first non-empty wins):
 * - NEXT_PUBLIC_API_URL
 * - NEXT_PUBLIC_API_BASE_URL
 *
 * Browser default: same-origin Next proxy `/api/backend` → FastAPI (see `app/api/backend/[[...path]]/route.ts`).
 * Set NEXT_PUBLIC_API_USE_DIRECT=1 to call FastAPI from the browser (requires CORS; Mia API allows *).
 */

import { resolveLanBackendUrl } from "@/lib/backendPublicUrl";

export function getPublicApiUrlRaw(): string {
  const a = (process.env.NEXT_PUBLIC_API_URL || "").trim();
  const b = (process.env.NEXT_PUBLIC_API_BASE_URL || "").trim();
  return (a || b).replace(/\/$/, "");
}

export function isLoopbackApiEnv(): boolean {
  const raw = getPublicApiUrlRaw();
  if (!raw) {
    return true;
  }
  return (
    raw.includes("localhost") ||
    raw.includes("127.0.0.1") ||
    raw.includes("://0.0.0.0") ||
    raw.includes("://[::1]")
  );
}

/** Browser: base URL for axios (includes `/api/backend` proxy when using default loopback). */
export function getBrowserApiBase(): string {
  if (typeof window === "undefined") {
    return getServerApiBase();
  }
  const useDirect = (process.env.NEXT_PUBLIC_API_USE_DIRECT || "").trim() === "1";
  const raw = getPublicApiUrlRaw();
  if (useDirect && raw) {
    return resolveLanBackendUrl(raw);
  }
  if (!raw || isLoopbackApiEnv()) {
    return `${window.location.origin}/api/backend`;
  }
  return resolveLanBackendUrl(raw);
}

/** SSR / server components: talk to FastAPI directly. */
export function getServerApiBase(): string {
  const internal = (process.env.BACKEND_INTERNAL_URL || "").trim().replace(/\/$/, "");
  if (internal) {
    return internal;
  }
  const raw = getPublicApiUrlRaw();
  if (raw) {
    return resolveLanBackendUrl(raw);
  }
  return "http://127.0.0.1:8000";
}
