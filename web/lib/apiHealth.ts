import { getBrowserApiBase } from "@/lib/apiConfig";

/** Lightweight probe via the same path the UI uses (Next proxy or direct). */
export async function probeBackendHealth(timeoutMs = 5000): Promise<boolean> {
  if (typeof window === "undefined") {
    return true;
  }
  const base = getBrowserApiBase().replace(/\/$/, "");
  try {
    const ctrl = new AbortController();
    const t = window.setTimeout(() => ctrl.abort(), timeoutMs);
    const r = await fetch(`${base}/health`, { method: "GET", cache: "no-store", signal: ctrl.signal });
    window.clearTimeout(t);
    return r.ok;
  } catch {
    return false;
  }
}
