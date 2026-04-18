import type { CandlestickData } from "lightweight-charts";

import { round2 } from "@/lib/format";

/** Line series point for cumulative PnL / equity overlays (lightweight-charts `setData`). */
export type LinePoint = { time: number; value: number };

/** Ignore garbage timestamps (0, NaN) that would pin a point at 1970 or break ordering. */
const MIN_CHART_UNIX_SEC = 1_000_000_000;

/**
 * Sort by time ascending, dedupe equal times (last wins), drop non-finite values/times.
 * Call after building cumulative PnL from trades.
 */
export function normalizeLineSeriesByTime(points: LinePoint[]): LinePoint[] {
  const cleaned = points.filter(
    (p) =>
      Number.isFinite(p.time) &&
      p.time >= MIN_CHART_UNIX_SEC &&
      Number.isFinite(p.value),
  );
  if (!cleaned.length) {
    return [];
  }
  cleaned.sort((a, b) => a.time - b.time);
  const map = new Map<number, number>();
  for (const p of cleaned) {
    map.set(p.time, round2(p.value));
  }
  return Array.from(map.entries())
    .sort((a, b) => a[0] - b[0])
    .map(([time, value]) => ({ time, value }));
}

/**
 * Full pipeline for the blue cumulative PnL line: sort, dedupe by `time`, 2dp values.
 * Bad vertical drops are usually fixed upstream by skipping invalid timestamps / NaN pnls in `Chart.tsx`.
 */
export function sanitizePnlLineSeries(raw: LinePoint[]): LinePoint[] {
  return normalizeLineSeriesByTime(raw);
}

/** Merge candle updates by time so WS/polls extend one series instead of wiping history. */
export function mergeCandleSeries(prev: CandlestickData[], incoming: CandlestickData[]): CandlestickData[] {
  if (!incoming.length) {
    return prev;
  }
  if (!prev.length) {
    return [...incoming].sort((a, b) => Number(a.time) - Number(b.time));
  }
  const map = new Map<number, CandlestickData>();
  for (const c of prev) {
    map.set(Number(c.time), c);
  }
  for (const c of incoming) {
    map.set(Number(c.time), c);
  }
  return Array.from(map.values()).sort((a, b) => Number(a.time) - Number(b.time));
}
