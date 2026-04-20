import type { Trade } from "@workspace/db";

const TRADING_DAYS_PER_YEAR = 252;

function dayKey(d: Date): string {
  return d.toISOString().slice(0, 10);
}

/**
 * Compute an annualized Sharpe ratio from realized trade PnL.
 *
 * We bucket closed trades into UTC days, then compute each day's
 * return as (sum of day pnl) / (equity at start of day). Equity
 * compounds from the supplied initial capital. We require at least
 * 2 distinct trading days; otherwise we return 0 (insufficient data).
 *
 * Risk-free rate is treated as 0 — fine for short-horizon paper/live
 * crypto-style strategies and matches the prior assumption.
 */
export function calcSharpeRatio(
  closedTrades: { timestamp: Date; pnl: number | null }[],
  initialCapital: number,
): number {
  if (initialCapital <= 0 || closedTrades.length === 0) return 0;

  const byDay = new Map<string, number>();
  const sorted = [...closedTrades]
    .filter((t) => t.pnl !== null && Number.isFinite(t.pnl))
    .sort((a, b) => a.timestamp.getTime() - b.timestamp.getTime());

  for (const t of sorted) {
    const k = dayKey(t.timestamp);
    byDay.set(k, (byDay.get(k) ?? 0) + (t.pnl ?? 0));
  }

  const days = [...byDay.entries()].sort(([a], [b]) => a.localeCompare(b));
  if (days.length < 2) return 0;

  let equity = initialCapital;
  const dailyReturns: number[] = [];
  for (const [, pnl] of days) {
    if (equity <= 0) break;
    dailyReturns.push(pnl / equity);
    equity += pnl;
  }

  if (dailyReturns.length < 2) return 0;

  const mean =
    dailyReturns.reduce((a, b) => a + b, 0) / dailyReturns.length;
  const variance =
    dailyReturns.reduce((a, b) => a + (b - mean) ** 2, 0) /
    (dailyReturns.length - 1); // sample std
  const std = Math.sqrt(variance);

  if (std === 0 || !Number.isFinite(std)) return 0;

  const annualized = (mean / std) * Math.sqrt(TRADING_DAYS_PER_YEAR);
  if (!Number.isFinite(annualized)) return 0;

  // Clamp to a reasonable display range — anything beyond ±10 is almost
  // certainly an artifact of too few samples rather than genuine alpha.
  const clamped = Math.max(-10, Math.min(10, annualized));
  return Math.round(clamped * 100) / 100;
}

export type { Trade };
