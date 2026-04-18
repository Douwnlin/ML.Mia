/** Max tradable symbols for dashboard + POST /set-asset (aligned with API). */
export const MAX_DASHBOARD_ASSETS = 5;

function norm(s: string): string {
  return String(s).trim().replace("/", "-");
}

/** Dedupe and cap; used after toggles (does not force a prior chart back into the list). */
export function dedupeAndCapAssets(raw: string[]): string[] {
  const seen = new Set<string>();
  const out: string[] = [];
  for (const s of raw) {
    const x = norm(s);
    if (!x || seen.has(x)) {
      continue;
    }
    seen.add(x);
    out.push(x);
    if (out.length >= MAX_DASHBOARD_ASSETS) {
      break;
    }
  }
  return out.length ? out : ["BTC-USD"];
}

/** Dedupe, cap length, ensure chart symbol is included when merging legacy / cached lists. */
export function normalizeSelectedAssets(chartSymbol: string, raw?: string[] | null): string[] {
  const chart = norm(chartSymbol) || "BTC-USD";
  const fallback = [chart];
  if (!raw?.length) {
    return fallback;
  }
  const seen = new Set<string>();
  const out: string[] = [];
  for (const s of raw) {
    const x = norm(s);
    if (!x || seen.has(x)) {
      continue;
    }
    seen.add(x);
    out.push(x);
    if (out.length >= MAX_DASHBOARD_ASSETS) {
      break;
    }
  }
  if (out.length === 0) {
    return fallback;
  }
  if (!out.includes(chart)) {
    return [chart, ...out.filter((a) => a !== chart)].slice(0, MAX_DASHBOARD_ASSETS);
  }
  return out;
}

/** Add/remove symbol; always leaves at least one symbol (defaults to BTC-USD). */
export function toggleAssetInList(current: string[], symbol: string): string[] {
  const sym = norm(symbol);
  if (!sym) {
    return current;
  }
  if (current.includes(sym)) {
    const next = current.filter((s) => s !== sym);
    return next.length ? next : ["BTC-USD"];
  }
  if (current.length >= MAX_DASHBOARD_ASSETS) {
    return current;
  }
  return [...current, sym];
}
