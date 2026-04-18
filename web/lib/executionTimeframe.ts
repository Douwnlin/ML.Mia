/**
 * Execution / chart candle intervals synced with sim_state.timeframe and POST /timeframe.
 * *auto* = bot picks 1m/5m/15m each cycle from recent volatility (see GET /status effective_timeframe).
 */
export const EXECUTION_TIMEFRAMES = ["1m", "5m", "15m", "auto"] as const;
export type ExecutionTimeframe = (typeof EXECUTION_TIMEFRAMES)[number];

export function isExecutionTimeframe(s: string): s is ExecutionTimeframe {
  return (EXECUTION_TIMEFRAMES as readonly string[]).includes(s);
}

export function normalizeExecutionTimeframe(s: string | null | undefined): ExecutionTimeframe {
  const t = String(s || "").trim();
  if (t === "10m") return "15m";
  return isExecutionTimeframe(t) ? t : "1m";
}

/** Concrete TF for display when mode is auto (from API effective_timeframe). */
export function formatExecutionTimeframeLabel(tf: ExecutionTimeframe, effective?: string | null): string {
  if (tf !== "auto") return tf;
  const e = (effective || "").trim();
  return e ? `auto → ${e}` : "auto";
}

/**
 * Prefer `localStorage[storageKey]` when set so a slow GET /status cannot overwrite
 * the user's newly chosen TF (e.g. Auto) before POST /timeframe is visible on the server.
 */
export function mergeExecutionTimeframeFromStatus(
  storageKey: string,
  serverTimeframe: string | null | undefined,
): ExecutionTimeframe {
  if (typeof window !== "undefined") {
    const stored = localStorage.getItem(storageKey);
    if (stored != null && stored.trim() !== "") {
      return normalizeExecutionTimeframe(stored);
    }
  }
  return normalizeExecutionTimeframe(serverTimeframe);
}
