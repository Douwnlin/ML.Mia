/**
 * When the Next app is opened via a LAN IP (e.g. http://192.168.1.5:3000), keeping
 * NEXT_PUBLIC_*_URL=http://localhost:8000 would send API/WebSocket traffic to the wrong host.
 * Remap loopback env URLs to the current page hostname so :8000 hits the same machine as :3000.
 */
export function resolveLanBackendUrl(envUrl: string): string {
  const trimmed = envUrl.replace(/\/$/, "");
  if (typeof window === "undefined") {
    return trimmed;
  }
  if (trimmed.includes("://api:")) {
    return `${window.location.protocol}//${window.location.hostname}:8000`;
  }
  try {
    const u = new URL(trimmed);
    const envIsLoopback = u.hostname === "localhost" || u.hostname === "127.0.0.1";
    const pageHost = window.location.hostname;
    const pageIsLan = pageHost !== "localhost" && pageHost !== "127.0.0.1";
    if (envIsLoopback && pageIsLan) {
      u.hostname = pageHost;
      return u.toString().replace(/\/$/, "");
    }
  } catch {
    // keep trimmed
  }
  return trimmed;
}

/**
 * WebSocket base URL: LAN remapping (see {@link resolveLanBackendUrl}) plus **HTTPS** pages require
 * `wss:` — browsers block `ws:` from `https:` pages (mixed content).
 */
export function resolveWebSocketUrl(envWs: string): string {
  const afterLan = resolveLanBackendUrl(envWs.replace(/\/$/, ""));
  if (typeof window === "undefined") {
    return afterLan;
  }
  try {
    const u = new URL(afterLan);
    if (window.location.protocol === "https:" && u.protocol === "ws:") {
      u.protocol = "wss:";
      return u.toString().replace(/\/$/, "");
    }
  } catch {
    // keep afterLan
  }
  return afterLan;
}
