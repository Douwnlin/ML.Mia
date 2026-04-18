import type { CandlestickData } from "lightweight-charts";

import type { DecisionMarker } from "@/components/widgets";

/** Unix seconds; API may send ms (13+ digits). */
export function normalizeDecisionTimestamp(ts: unknown): number | null {
  const n = Number(ts);
  if (!Number.isFinite(n)) {
    return null;
  }
  return n > 1e12 ? Math.floor(n / 1000) : Math.floor(n);
}

export function normalizeDecisionMarkers(rows: unknown): DecisionMarker[] {
  if (!Array.isArray(rows)) {
    return [];
  }
  const out: DecisionMarker[] = [];
  for (const r of rows) {
    if (!r || typeof r !== "object") {
      continue;
    }
    const o = r as Record<string, unknown>;
    const ts = normalizeDecisionTimestamp(o.timestamp);
    const price = Number(o.price);
    const raw = String(o.decision || "").toLowerCase();
    const decision = raw === "buy" || raw === "sell" || raw === "hold" ? raw : "hold";
    if (ts == null || !Number.isFinite(price)) {
      continue;
    }
    out.push({ timestamp: ts, price, decision });
  }
  const byTs = new Map<number, DecisionMarker>();
  for (const m of out) {
    byTs.set(m.timestamp, m);
  }
  return Array.from(byTs.values()).sort((a, b) => a.timestamp - b.timestamp);
}

function candleOpenTimeSeconds(c: CandlestickData): number | null {
  const t = c.time as unknown;
  if (typeof t === "number" && Number.isFinite(t)) {
    return t > 1e12 ? Math.floor(t / 1000) : Math.floor(t);
  }
  return null;
}

/**
 * Snap each marker to the candle bar `time` it belongs to, then one marker per bar (last wins).
 * Prevents stacked BUY/SELL/HOLD labels when timestamps differ slightly or sit between bar opens.
 */
export function alignDecisionMarkersToCandles<T extends { timestamp: number; price: number; decision: string }>(
  markers: T[],
  candles: CandlestickData[],
): T[] {
  if (!markers.length) {
    return [];
  }
  const times = Array.from(
    new Set(candles.map(candleOpenTimeSeconds).filter((x): x is number => x != null)),
  ).sort((a, b) => a - b);
  if (!times.length) {
    const map = new Map<number, T>();
    for (const m of markers) {
      const ts = normalizeDecisionTimestamp(m.timestamp);
      if (ts == null) continue;
      map.set(ts, { ...m, timestamp: ts });
    }
    return Array.from(map.values()).sort((a, b) => a.timestamp - b.timestamp);
  }

  const snapToBarOpen = (raw: number): number => {
    const t = normalizeDecisionTimestamp(raw);
    if (t == null) return times[0];
    if (t <= times[0]) return times[0];
    if (t >= times[times.length - 1]) return times[times.length - 1];
    let lo = 0;
    let hi = times.length - 1;
    let ans = times[0];
    while (lo <= hi) {
      const mid = (lo + hi) >> 1;
      if (times[mid] <= t) {
        ans = times[mid];
        lo = mid + 1;
      } else {
        hi = mid - 1;
      }
    }
    return ans;
  };

  const map = new Map<number, T>();
  for (const m of markers) {
    const bar = snapToBarOpen(m.timestamp);
    map.set(bar, { ...m, timestamp: bar });
  }
  return Array.from(map.values()).sort((a, b) => a.timestamp - b.timestamp);
}
