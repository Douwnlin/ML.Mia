import { db, tradeOutcomesTable } from "@workspace/db";
import { logger } from "./logger.js";

/**
 * Record a closed trade outcome with MFE/MAE so the exit-optimizer can learn
 * ideal TP/SL per (grade, regime) bucket. Safe to call from every close path
 * — wraps in try/catch and never throws into the caller.
 */
export async function recordTradeOutcome(args: {
  symbol: string;
  mode: "live" | "paper";
  entryPrice: number;
  exitPrice: number;
  quantity: number;
  openedAt: Date | string;
  mfePrice: number | null;
  maePrice: number | null;
  regime: string | null;
  tradeGrade: string | null;
  exitReason: string;
}): Promise<void> {
  try {
    const {
      symbol, mode, entryPrice, exitPrice, quantity, openedAt,
      mfePrice, maePrice, regime, tradeGrade, exitReason,
    } = args;
    if (entryPrice <= 0 || quantity <= 0) return;
    const pnl = Math.round((exitPrice - entryPrice) * quantity * 100) / 100;
    const pnlPercent = ((exitPrice - entryPrice) / entryPrice) * 100;
    // MFE = max favorable (highest price seen) → upside swing in % above entry.
    // MAE = min adverse (lowest price seen) → downside swing in % below entry.
    // Always fold the exit price into MFE/MAE so the close-tick extreme is captured
    // even when the running tracker hasn't been refreshed since the last sweep.
    const mfe = Math.max(mfePrice ?? entryPrice, exitPrice, entryPrice);
    const mae = Math.min(maePrice ?? entryPrice, exitPrice, entryPrice);
    const mfePercent = ((mfe - entryPrice) / entryPrice) * 100;
    const maePercent = ((mae - entryPrice) / entryPrice) * 100;
    const holdSeconds = Math.max(0, Math.floor((Date.now() - new Date(openedAt).getTime()) / 1000));
    await db.insert(tradeOutcomesTable).values({
      symbol, mode, entryPrice, exitPrice, quantity,
      pnl, pnlPercent, mfePercent, maePercent,
      holdSeconds, regime: regime ?? "unknown",
      tradeGrade: tradeGrade ?? null,
      exitReason,
    });
    bumpCloseCounter();
  } catch (err) {
    logger.warn({ err }, "recordTradeOutcome failed");
  }
}

// Counter so the optimizer knows when to refresh its cache.
let closeCounter = 0;
export function bumpCloseCounter() { closeCounter++; }
export function getCloseCounter(): number { return closeCounter; }
