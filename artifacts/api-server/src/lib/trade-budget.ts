import { db, tradesTable, positionsTable, securedEarningsTable, agentConfigTable } from "@workspace/db";
import { and, eq } from "drizzle-orm";
import { getCurrentPrice } from "./trading-engine.js";
import { gbpToUsd } from "./fx.js";

// Paper-mode starting capital is fixed at exactly £100.
const PAPER_INITIAL_GBP = 100;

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
    initialCash = (await gbpToUsd(PAPER_INITIAL_GBP)) + adjustment;
  }
  const cashBalance = initialCash - buyCost + sellReceipts - securedEarnings;
  return cashBalance + positionValue + securedEarnings;
}

/**
 * Per-symbol USD budget = (deployable × tradeSizePercent/100) ÷ numSymbols,
 * where deployable = totalValue − securedEarnings.
 * If tradeSizePercent is null/0, the full deployable book is used (100%).
 * The agent must never let any single symbol's *current position value*
 * exceed this share — keeps holdings balanced across the watchlist so no
 * asset becomes a "stuck bag".
 */
export async function getPerSymbolBudget(
  mode: "live" | "paper",
  numSymbols: number,
): Promise<number> {
  if (numSymbols <= 0) return 0;
  const total = await getTotalValue(mode);
  const earnings = await db
    .select()
    .from(securedEarningsTable)
    .where(eq(securedEarningsTable.mode, mode));
  const secured = earnings.reduce((s, e) => s + e.amount, 0);
  const deployable = Math.max(0, total - secured);

  const configs = await db.select().from(agentConfigTable).limit(1);
  const pctRaw = configs[0]?.tradeSizePercent;
  const pct =
    pctRaw !== null && pctRaw !== undefined && Number(pctRaw) > 0
      ? Math.min(100, Number(pctRaw)) / 100
      : 1;

  return (deployable * pct) / numSymbols;
}

/**
 * USD headroom we can still BUY for one symbol before its position value
 * would exceed the per-symbol share of deployable equity.
 */
export async function getSymbolBuyHeadroomUsd(
  mode: "live" | "paper",
  symbol: string,
  numSymbols: number,
): Promise<number> {
  const budget = await getPerSymbolBudget(mode, numSymbols);
  const positions = await db
    .select()
    .from(positionsTable)
    .where(and(eq(positionsTable.mode, mode), eq(positionsTable.symbol, symbol)));
  const currentValue = positions.reduce(
    (s, p) => s + getCurrentPrice(p.symbol) * p.quantity,
    0,
  );
  return Math.max(0, budget - currentValue);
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
