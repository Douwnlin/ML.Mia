/** True when the UI is served from loopback — browser `offline` events are unreliable here and should not dim the dashboard. */

export function isLocalDevHost(): boolean {
  if (typeof window === "undefined") {
    return false;
  }
  const h = window.location.hostname.toLowerCase();
  return h === "localhost" || h === "127.0.0.1" || h === "[::1]" || h === "0.0.0.0";
}
