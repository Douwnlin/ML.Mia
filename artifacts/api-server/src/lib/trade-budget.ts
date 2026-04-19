import { db, tradesTable, positionsTable, securedEarningsTable, agentConfigTable } from "@workspace/db";
import { eq } from "drizzle-orm";
import { getCurrentPrice } from "./trading-engine.js";

const PAPER_INITIAL_CASH = 10 / 0.79;

export async function getTotalValue(mode: "live" | "paper"): Promise<number> {
  const trades = await db.select().from(tradesTable).where(eq(tradesTable.mode, mode));
  const buyCost = trades.filter(t => t.action === "BUY").reduce((s, t) => s + t.price * t.quantity, 0);
  const sellReceipts = trades.filter(t => t.action === "SELL").reduce((s, t) => s + t.price * t.quantity, 0);

  const earnings = await db.select().from(securedEarningsTable).where(eq(securedEarningsTable.mode, mode));
  const securedEarnings = earnings.reduce((s, e) => s + e.amount, 0);

  const positions = await db.select().from(positionsTable).where(eq(positionsTable.mode, mode));
  const positionValue = positions.reduce((s, p) => s + getCurrentPrice(p.symbol) * p.quantity, 0);

  let initialCash = 0;
  if (mode === "paper") {
    const configs = await db.select().from(agentConfigTable).limit(1);
    const adjustment = configs[0]?.paperCashAdjustment ?? 0;
    initialCash = PAPER_INITIAL_CASH + adjustment;
  }
  const cashBalance = initialCash - buyCost + sellReceipts - securedEarnings;
  return cashBalance + positionValue + securedEarnings;
}

/**
 * Compute the per-trade USD budget for a BUY.
 * Priority:
 *   1. tradeSizePercent  → totalValue × (pct / 100)
 *   2. tradeSizeUsd      → fixed dollar (legacy)
 *   3. null              → caller falls back to confidence × maxPositionSize sizing
 */
export async function computeTradeBudget(
  mode: "live" | "paper",
  config: { tradeSizePercent?: number | null; tradeSizeUsd?: number | null } | null | undefined,
): Promise<number | null> {
  const pct = config?.tradeSizePercent;
  if (pct !== null && pct !== undefined && pct > 0) {
    const total = await getTotalValue(mode);
    const budget = total * (pct / 100);
    return budget > 0 ? Math.round(budget * 100) / 100 : null;
  }
  const usd = config?.tradeSizeUsd;
  if (usd !== null && usd !== undefined && usd > 0) return usd;
  return null;
}
