import { db, agentConfigTable, positionsTable, tradesTable, securedEarningsTable } from "@workspace/db";
import { and, eq } from "drizzle-orm";
import { getCurrentPrice, getLatestIndicators } from "./trading-engine.js";
import { detectRegime, recordOutcome } from "./self-learning.js";
import { logger } from "./logger.js";

const TICK_MS = 1000;

let started = false;
let running = false;

async function sweepMode(mode: "live" | "paper", takeProfitPct: number | null, stopLossPct: number | null, strategy: string) {
  if (takeProfitPct === null && stopLossPct === null) return 0;
  const positions = await db.select().from(positionsTable).where(eq(positionsTable.mode, mode));
  let closed = 0;
  for (const pos of positions) {
    if (pos.avgCost <= 0 || pos.quantity <= 0) continue;
    const price = getCurrentPrice(pos.symbol);
    const pnlPct = ((price - pos.avgCost) / pos.avgCost) * 100;
    let triggerReason: string | null = null;
    if (takeProfitPct !== null && pnlPct >= takeProfitPct) {
      triggerReason = `Take-profit hit: PnL ${pnlPct.toFixed(2)}% ≥ target ${takeProfitPct}% — closing position`;
    } else if (stopLossPct !== null && pnlPct <= -stopLossPct) {
      triggerReason = `Stop-loss hit: PnL ${pnlPct.toFixed(2)}% ≤ -${stopLossPct}% — closing position`;
    }
    if (!triggerReason) continue;

    const pnl = Math.round((price - pos.avgCost) * pos.quantity * 100) / 100;
    await db.delete(positionsTable)
      .where(and(eq(positionsTable.symbol, pos.symbol), eq(positionsTable.mode, mode)));

    const tagged = mode === "paper" ? "[PAPER] " + triggerReason : triggerReason;
    const [trade] = await db.insert(tradesTable).values({
      symbol: pos.symbol,
      action: "SELL",
      quantity: pos.quantity,
      price,
      confidence: 1,
      pnl,
      strategy,
      reasoning: tagged,
      mode,
    }).returning();

    if (pnl > 0 && trade) {
      await db.insert(securedEarningsTable).values({
        mode, amount: pnl, symbol: pos.symbol,
        source: triggerReason.startsWith("Take-profit") ? "take-profit" : "stop-loss",
        tradeId: trade.id,
      });
    }
    try {
      const ind = getLatestIndicators(pos.symbol);
      const regime = detectRegime(ind, price);
      const holdSeconds = Math.max(0, Math.floor((Date.now() - new Date(pos.openedAt).getTime()) / 1000));
      await recordOutcome({
        symbol: pos.symbol, strategy, mode,
        entryPrice: pos.avgCost, exitPrice: price, quantity: pos.quantity,
        pnl, regime, indicators: ind, holdSeconds,
      });
    } catch (e) {
      logger.warn({ err: e }, "recordOutcome failed in risk monitor");
    }
    closed++;
    logger.info({ mode, symbol: pos.symbol, pnl, pnlPct, trigger: triggerReason }, "Risk monitor closed position");
  }
  return closed;
}

async function tick() {
  if (running) return;
  running = true;
  try {
    const configs = await db.select().from(agentConfigTable).limit(1);
    const config = configs[0];
    const tp = config?.takeProfitPercent ?? null;
    const sl = config?.stopLossPercent ?? null;
    if (tp === null && sl === null) return;
    const strategy = config?.strategy || "momentum";
    await Promise.all([
      sweepMode("live", tp, sl, strategy),
      sweepMode("paper", tp, sl, strategy),
    ]);
  } catch (err) {
    logger.error({ err }, "Risk monitor tick failed");
  } finally {
    running = false;
  }
}

export function startRiskMonitor() {
  if (started) return;
  started = true;
  setInterval(tick, TICK_MS);
  logger.info({ tickMs: TICK_MS }, "Risk monitor started");
}
