import { db, agentConfigTable, positionsTable, tradesTable, securedEarningsTable } from "@workspace/db";
import { and, eq } from "drizzle-orm";
import { getCurrentPrice, getLatestIndicators, getRecentCloses } from "./trading-engine.js";
import { detectRegime, recordOutcome, coerceRegime } from "./self-learning.js";
import { logger } from "./logger.js";
import { recordTradeOutcome } from "./exit-outcomes.js";
import { snapshotToIndicators } from "./pwin-model.js";

const TICK_MS = 250;

// Smart-exit rule constants — tuned for patience: don't bail on slow-but-fine
// positions, and let winners run further before trailing/breakeven kicks in.
const STAGNATION_MS = 30 * 60 * 1000;          // 30 minutes (was 10)
const STAGNATION_MAX_PNL_PCT = 0.0;            // only kill flat-or-losing (was +0.2%)
const BREAKEVEN_TRIGGER_PCT = 1.0;             // +1.0% → arm breakeven (was +0.5%)
const TRAILING_TRIGGER_PCT = 2.0;              // +2.0% → arm trailing (was +1.0%)
const TRAIL_DRAWDOWN_PCT = 1.0;                // sell on 1.0% drop from peak (was 0.5%)
const FLAT_LOOKBACK_CANDLES = 20;              // require 2x sustained chop (was 10)
const FLAT_RANGE_PCT = 0.3;                    // < 0.3% range → flat
const MIN_AGE_FOR_RULES_MS = 3 * 60 * 1000;    // 3 min hold before smart exits (was 1 min)

let started = false;
let lastTickAt = 0;
let lastTickOk = true;
let lastTickError: string | null = null;
let totalTicks = 0;

export function getRiskMonitorHeartbeat() {
  return { started, lastTickAt, lastTickOk, lastTickError, totalTicks, tickIntervalMs: TICK_MS };
}
let running = false;

type PosState = { peakPnlPct: number; breakeven: boolean; trailing: boolean };
const posState = new Map<string, PosState>();

function key(mode: string, symbol: string) { return `${mode}:${symbol}`; }
function getPosState(mode: string, symbol: string): PosState {
  const k = key(mode, symbol);
  let s = posState.get(k);
  if (!s) {
    s = { peakPnlPct: -Infinity, breakeven: false, trailing: false };
    posState.set(k, s);
  }
  return s;
}
function clearPosState(mode: string, symbol: string) { posState.delete(key(mode, symbol)); }

/**
 * Read-only preview: would the risk monitor close `pos` right now?
 * Uses the live PosState snapshot but does NOT mutate it (we work on a copy)
 * so callers can probe inspector views without polluting trailing/breakeven
 * arming state. Returns null if no exit rule would fire.
 */
export function previewRiskMonitorTrigger(
  mode: "live" | "paper",
  pos: { symbol: string; openedAt: Date; avgCost: number; quantity: number },
  takeProfitPct: number | null,
  stopLossPct: number | null,
): { reason: string | null; pnlPct: number; price: number } {
  const price = getCurrentPrice(pos.symbol);
  const pnlPct = pos.avgCost > 0 ? ((price - pos.avgCost) / pos.avgCost) * 100 : 0;
  const live = getPosState(mode, pos.symbol);
  const snapshot: PosState = { peakPnlPct: live.peakPnlPct, breakeven: live.breakeven, trailing: live.trailing };
  const reason = decideTriggerReason(pos, price, pnlPct, snapshot, takeProfitPct, stopLossPct);
  return { reason, pnlPct, price };
}

function decideTriggerReason(
  pos: { symbol: string; openedAt: Date; avgCost: number; quantity: number },
  price: number,
  pnlPct: number,
  state: PosState,
  takeProfitPct: number | null,
  stopLossPct: number | null,
): string | null {
  // 1) Hard stop-loss (always wins)
  if (stopLossPct !== null && pnlPct <= -stopLossPct) {
    return `Stop-loss hit: PnL ${pnlPct.toFixed(2)}% ≤ -${stopLossPct}% — closing position`;
  }

  // Update state flags based on current PnL
  if (pnlPct > state.peakPnlPct) state.peakPnlPct = pnlPct;
  if (pnlPct >= TRAILING_TRIGGER_PCT) state.trailing = true;
  if (pnlPct >= BREAKEVEN_TRIGGER_PCT) state.breakeven = true;

  // 2) Trailing stop — once armed, exit if PnL falls TRAIL_DRAWDOWN_PCT below peak
  if (state.trailing && state.peakPnlPct - pnlPct >= TRAIL_DRAWDOWN_PCT) {
    return `Trailing stop: PnL ${pnlPct.toFixed(2)}% dropped ${(state.peakPnlPct - pnlPct).toFixed(2)}% below peak ${state.peakPnlPct.toFixed(2)}% — locking gains`;
  }

  // 3) Breakeven stop — once armed (saw +0.5%), exit if PnL drops to/under 0
  if (state.breakeven && pnlPct <= 0) {
    return `Breakeven stop: PnL ${pnlPct.toFixed(2)}% — exiting after seeing +${state.peakPnlPct.toFixed(2)}% peak`;
  }

  // 4) Fixed take-profit (kept as backstop for graceful-shutdown override etc.)
  if (takeProfitPct !== null && pnlPct >= takeProfitPct) {
    return `Take-profit hit: PnL ${pnlPct.toFixed(2)}% ≥ target ${takeProfitPct}% — closing position`;
  }

  // Smart rules below need a minimum age so we don't kill brand-new positions
  const ageMs = Date.now() - new Date(pos.openedAt).getTime();
  if (ageMs < MIN_AGE_FOR_RULES_MS) return null;

  // 5) Stagnation — held > 10min and PnL still under +0.2%
  if (ageMs >= STAGNATION_MS && pnlPct < STAGNATION_MAX_PNL_PCT) {
    return `Stagnation exit: held ${(ageMs / 60000).toFixed(1)}m with PnL only ${pnlPct.toFixed(2)}% (< +${STAGNATION_MAX_PNL_PCT}%) — closing`;
  }

  // 6) Momentum reversal — MACD histogram turned negative on a long
  try {
    const ind = getLatestIndicators(pos.symbol);
    if (ind.macdHistogram !== null && ind.macdHistogram < 0 && pnlPct < BREAKEVEN_TRIGGER_PCT) {
      return `Momentum exit: MACD histogram ${ind.macdHistogram.toFixed(4)} turned negative — exiting before reversal`;
    }
  } catch { /* indicators unavailable — skip */ }

  // 7) Flat-price exit — last N closes range < 0.3%
  try {
    const closes = getRecentCloses(pos.symbol, FLAT_LOOKBACK_CANDLES);
    if (closes.length >= FLAT_LOOKBACK_CANDLES) {
      const hi = Math.max(...closes);
      const lo = Math.min(...closes);
      const rangePct = lo > 0 ? ((hi - lo) / lo) * 100 : 0;
      if (rangePct < FLAT_RANGE_PCT && pnlPct < BREAKEVEN_TRIGGER_PCT) {
        return `Flat-price exit: ${FLAT_LOOKBACK_CANDLES}-candle range ${rangePct.toFixed(2)}% < ${FLAT_RANGE_PCT}% — no momentum, closing`;
      }
    }
  } catch { /* candles unavailable — skip */ }

  return null;
}

function sourceTagFor(reason: string): "take-profit" | "stop-loss" | "trailing-stop" | "breakeven-stop" | "stagnation" | "momentum-exit" | "flat-exit" {
  if (reason.startsWith("Take-profit")) return "take-profit";
  if (reason.startsWith("Stop-loss")) return "stop-loss";
  if (reason.startsWith("Trailing stop")) return "trailing-stop";
  if (reason.startsWith("Breakeven")) return "breakeven-stop";
  if (reason.startsWith("Stagnation")) return "stagnation";
  if (reason.startsWith("Momentum exit")) return "momentum-exit";
  if (reason.startsWith("Flat-price")) return "flat-exit";
  return "take-profit";
}

async function sweepMode(mode: "live" | "paper", takeProfitPct: number | null, stopLossPct: number | null, strategy: string) {
  const positions = await db.select().from(positionsTable).where(eq(positionsTable.mode, mode));
  // Garbage-collect state for positions that no longer exist (closed manually, etc.)
  const liveKeys = new Set(positions.map(p => key(mode, p.symbol)));
  for (const k of [...posState.keys()]) {
    if (k.startsWith(`${mode}:`) && !liveKeys.has(k)) posState.delete(k);
  }

  let closed = 0;
  for (const pos of positions) {
    if (pos.avgCost <= 0 || pos.quantity <= 0) continue;
    const price = getCurrentPrice(pos.symbol);
    const pnlPct = ((price - pos.avgCost) / pos.avgCost) * 100;
    const state = getPosState(mode, pos.symbol);

    // --- Update MFE/MAE for self-optimising exit engine ---
    const newMfe = Math.max(pos.mfePrice ?? pos.avgCost, price);
    const newMae = Math.min(pos.maePrice ?? pos.avgCost, price);
    if (newMfe !== pos.mfePrice || newMae !== pos.maePrice) {
      try {
        await db.update(positionsTable)
          .set({ mfePrice: newMfe, maePrice: newMae })
          .where(and(eq(positionsTable.symbol, pos.symbol), eq(positionsTable.mode, mode)));
        pos.mfePrice = newMfe;
        pos.maePrice = newMae;
      } catch { /* non-fatal */ }
    }

    // Per-position adaptive TP/SL overrides win over global config
    const effTp = pos.tpPercentOverride ?? takeProfitPct;
    const effSl = pos.slPercentOverride ?? stopLossPct;
    const triggerReason = decideTriggerReason(pos, price, pnlPct, state, effTp, effSl);
    if (!triggerReason) continue;

    const pnl = Math.round((price - pos.avgCost) * pos.quantity * 100) / 100;
    await db.delete(positionsTable)
      .where(and(eq(positionsTable.symbol, pos.symbol), eq(positionsTable.mode, mode)));
    clearPosState(mode, pos.symbol);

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
        source: sourceTagFor(triggerReason),
        tradeId: trade.id,
      });
    }
    try {
      const ind = getLatestIndicators(pos.symbol);
      const regime = detectRegime(ind, price);
      const holdSeconds = Math.max(0, Math.floor((Date.now() - new Date(pos.openedAt).getTime()) / 1000));
      await recordOutcome({
        symbol: pos.symbol, strategy: pos.entryStrategy ?? strategy, mode,
        entryPrice: pos.avgCost, exitPrice: price, quantity: pos.quantity,
        pnl, regime: coerceRegime(pos.regimeAtEntry ?? regime),
        indicators: snapshotToIndicators(pos.entrySnapshot ?? null, ind), holdSeconds,
      });
      await recordTradeOutcome({
        symbol: pos.symbol, mode,
        entryPrice: pos.avgCost, exitPrice: price, quantity: pos.quantity,
        openedAt: pos.openedAt,
        mfePrice: pos.mfePrice ?? Math.max(pos.avgCost, price),
        maePrice: pos.maePrice ?? Math.min(pos.avgCost, price),
        regime: pos.regimeAtEntry ?? regime,
        tradeGrade: pos.tradeGrade ?? null,
        exitReason: sourceTagFor(triggerReason),
      });
      // Early-rotation: if this close shows a losing pattern on the symbol,
      // immediately re-evaluate rotation instead of waiting for the 15-min cycle.
      try {
        const { maybeTriggerEarlyRotation } = await import("./asset-rotation.js");
        const { getAllSymbols } = await import("./trading-engine.js");
        // Pass the FULL symbol universe so auto-swap can source replacements
        // from the broader market, not just from the user's existing watchlist.
        const universe = getAllSymbols().map((s) => s.symbol);
        await maybeTriggerEarlyRotation(mode, pos.symbol, pnl, universe);
      } catch (err) {
        logger.warn({ err, symbol: pos.symbol }, "early rotation trigger failed");
      }
    } catch (e) {
      logger.warn({ err: e }, "recordOutcome failed in risk monitor");
    }
    closed++;
    logger.info({ mode, symbol: pos.symbol, pnl, pnlPct, trigger: triggerReason }, "Risk monitor closed position");
    // Notify auto-config so it can run a tuning cycle every N closed trades.
    try {
      const { notifyTradeClosed } = await import("./auto-config.js");
      notifyTradeClosed(mode);
    } catch (err) {
      logger.warn({ err }, "auto-config notify failed");
    }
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
    const strategy = config?.strategy || "momentum";
    await Promise.all([
      sweepMode("live", tp, sl, strategy),
      sweepMode("paper", tp, sl, strategy),
    ]);
    lastTickAt = Date.now();
    lastTickOk = true;
    lastTickError = null;
    totalTicks += 1;
  } catch (err) {
    lastTickAt = Date.now();
    lastTickOk = false;
    lastTickError = String(err).slice(0, 200);
    totalTicks += 1;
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
