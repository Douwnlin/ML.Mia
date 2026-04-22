import { Router } from "express";
import { logger } from "../lib/logger.js";
import { db } from "@workspace/db";
import { agentConfigTable, tradesTable, positionsTable, securedEarningsTable } from "@workspace/db";
import { eq, desc, and } from "drizzle-orm";
import { resolveStrategy } from "../lib/strategy-picker.js";
import { computeTradeBudget, getSymbolBuyHeadroomUsd, getPerSymbolBudget } from "../lib/trade-budget.js";
import { startGracefulShutdown, getShutdownState } from "../lib/graceful-shutdown.js";
import {
  getLatestIndicators,
  generateTradingSignal,
  getCurrentPrice,
} from "../lib/trading-engine.js";
import { detectRegime, pickStrategyForContext, applyMemoryToSignal, recordOutcome, coerceRegime } from "../lib/self-learning.js";
import { callExternalModel, applyMiaGrade, type ModelMeta } from "../lib/external-model.js";
import { buildBrainConfig } from "../lib/agent-config.js";
import { adaptiveTpSlForGrade } from "../lib/adaptive-tp-sl.js";
import { getOptimalTpSl } from "../lib/exit-optimizer.js";
import { getCurrentThreshold, scheduleThresholdRecompute } from "../lib/threshold-optimizer.js";
import { recordTradeOutcome } from "../lib/exit-outcomes.js";
import { rotationAllowsEntry, maybeRefresh as refreshRotation, autoSwapWatchlist, countEligible } from "../lib/asset-rotation.js";
import { getMinPwinThreshold, predictPwin, schedulePwinRetrain, getRecentSymbolStats, makeEntrySnapshot, snapshotToIndicators } from "../lib/pwin-model.js";
import { predictNextRegime } from "../lib/regime-predictor.js";
import { calcSharpeRatio } from "../lib/sharpe.js";
import { getUsdToGbpRate, gbpToUsd, gbpToUsdSync, warmFxCache } from "../lib/fx.js";

const router = Router();

// Paper-mode starting capital is fixed at exactly £100 (GBP). It's stored in
// USD internally so the rest of the engine doesn't need currency awareness;
// we recompute the USD equivalent from the live USD→GBP rate so the user
// always sees a clean "£100.00" total at reset.
const PAPER_INITIAL_GBP = 100;

// Warm the FX cache at module load so the first request already has a value.
warmFxCache();

async function getPaperInitialCashUsd(): Promise<number> {
  return gbpToUsd(PAPER_INITIAL_GBP);
}
function getPaperInitialCashUsdSync(): number {
  return gbpToUsdSync(PAPER_INITIAL_GBP);
}

async function getPaperAdjustment(): Promise<number> {
  const configs = await db.select().from(agentConfigTable).limit(1);
  return configs[0]?.paperCashAdjustment ?? 0;
}

async function getAvailablePaperCash(): Promise<number> {
  const trades = await db.select().from(tradesTable).where(eq(tradesTable.mode, "paper"));
  const buyCost = trades.filter(t => t.action === "BUY").reduce((s, t) => s + t.price * t.quantity, 0);
  const sellReceipts = trades.filter(t => t.action === "SELL").reduce((s, t) => s + t.price * t.quantity, 0);
  const earnings = await db.select().from(securedEarningsTable).where(eq(securedEarningsTable.mode, "paper"));
  const securedEarnings = earnings.reduce((s, e) => s + e.amount, 0);
  const adjustment = await getPaperAdjustment();
  const initialCash = await getPaperInitialCashUsd();
  return initialCash + adjustment - buyCost + sellReceipts - securedEarnings;
}

function calcPaperOverview(trades: typeof tradesTable.$inferSelect[], positions: typeof positionsTable.$inferSelect[], securedEarnings: number, adjustment: number, initialCashUsd: number) {
  let positionValue = 0;
  let unrealizedPnl = 0;
  for (const pos of positions) {
    const price = getCurrentPrice(pos.symbol);
    positionValue += price * pos.quantity;
    unrealizedPnl += (price - pos.avgCost) * pos.quantity;
  }

  const closedPnl = trades.reduce((sum, t) => sum + (t.pnl || 0), 0);
  const buyCost = trades.filter(t => t.action === "BUY").reduce((s, t) => s + t.price * t.quantity, 0);
  const sellReceipts = trades.filter(t => t.action === "SELL").reduce((s, t) => s + t.price * t.quantity, 0);
  const startingCapital = initialCashUsd + adjustment;
  const cashBalance = Math.round((startingCapital - buyCost + sellReceipts - securedEarnings) * 100) / 100;

  const totalValue = Math.round((cashBalance + positionValue + securedEarnings) * 100) / 100;
  const totalPnl = Math.round((closedPnl + unrealizedPnl) * 100) / 100;
  const denom = startingCapital > 0 ? startingCapital : initialCashUsd;
  const totalPnlPercent = Math.round((totalPnl / denom) * 10000) / 100;

  const todayTrades = trades.filter(t => {
    const d = new Date(t.timestamp);
    return d.toDateString() === new Date().toDateString();
  });
  const dayPnl = Math.round(todayTrades.reduce((s, t) => s + (t.pnl || 0), 0) * 100) / 100;
  const dayPnlPercent = Math.round((dayPnl / denom) * 10000) / 100;

  const closedTrades = trades.filter(t => t.pnl !== null);
  const wins = closedTrades.filter(t => (t.pnl ?? 0) > 0).length;
  const losses = closedTrades.filter(t => (t.pnl ?? 0) <= 0).length;
  const winRate = closedTrades.length > 0
    ? Math.round((wins / closedTrades.length) * 10000) / 100
    : 0;

  const sharpeRatio = calcSharpeRatio(
    closedTrades.map((t) => ({ timestamp: t.timestamp, pnl: t.pnl })),
    Math.max(startingCapital, initialCashUsd),
  );
  const maxDrawdown = Math.max(0, -Math.min(totalPnlPercent, 0));

  return {
    cashBalance,
    securedEarnings: Math.round(securedEarnings * 100) / 100,
    totalValue,
    totalPnl,
    totalPnlPercent,
    dayPnl,
    dayPnlPercent,
    winRate,
    wins,
    losses,
    totalTrades: trades.filter(t => t.action !== "HOLD").length,
    openPositions: positions.length,
    sharpeRatio,
    maxDrawdown: Math.round(maxDrawdown * 100) / 100,
  };
}

// GET /api/simulator/overview
router.get("/overview", async (_req, res) => {
  const trades = await db.select().from(tradesTable).where(eq(tradesTable.mode, "paper")).orderBy(desc(tradesTable.timestamp));
  const positions = await db.select().from(positionsTable).where(eq(positionsTable.mode, "paper"));
  const earningsRows = await db.select().from(securedEarningsTable).where(eq(securedEarningsTable.mode, "paper"));
  const securedEarnings = earningsRows.reduce((s, e) => s + e.amount, 0);
  const adjustment = await getPaperAdjustment();
  const initialCashUsd = await getPaperInitialCashUsd();
  return res.json(calcPaperOverview(trades, positions, securedEarnings, adjustment, initialCashUsd));
});

// GET /api/simulator/earnings — secured earnings ledger (paper)
router.get("/earnings", async (_req, res) => {
  const rows = await db.select().from(securedEarningsTable)
    .where(eq(securedEarningsTable.mode, "paper"))
    .orderBy(desc(securedEarningsTable.createdAt));
  const total = Math.round(rows.reduce((s, e) => s + e.amount, 0) * 100) / 100;
  return res.json({
    total,
    entries: rows.map(r => ({
      id: r.id,
      symbol: r.symbol,
      amount: r.amount,
      source: r.source,
      tradeId: r.tradeId,
      createdAt: r.createdAt.toISOString(),
    })),
  });
});

// GET /api/simulator/positions
router.get("/positions", async (_req, res) => {
  const positions = await db.select().from(positionsTable).where(eq(positionsTable.mode, "paper"));
  const result = positions.map(pos => {
    const price = getCurrentPrice(pos.symbol);
    const marketValue = Math.round(price * pos.quantity * 100) / 100;
    const unrealizedPnl = Math.round((price - pos.avgCost) * pos.quantity * 100) / 100;
    const unrealizedPnlPercent = Math.round(((price - pos.avgCost) / pos.avgCost) * 10000) / 100;
    return {
      id: pos.id,
      symbol: pos.symbol,
      quantity: pos.quantity,
      avgCost: pos.avgCost,
      currentPrice: price,
      marketValue,
      unrealizedPnl,
      unrealizedPnlPercent,
      openedAt: pos.openedAt.toISOString(),
    };
  });
  return res.json(result);
});

// GET /api/simulator/trades
router.get("/trades", async (req, res) => {
  const { limit = "50" } = req.query as { limit?: string };
  const lim = Math.min(parseInt(limit) || 50, 200);
  const trades = await db.select().from(tradesTable)
    .where(eq(tradesTable.mode, "paper"))
    .orderBy(desc(tradesTable.timestamp))
    .limit(lim);
  return res.json(trades.map(t => ({
    id: t.id,
    symbol: t.symbol,
    action: t.action,
    quantity: t.quantity,
    price: t.price,
    confidence: t.confidence,
    pnl: t.pnl ?? null,
    strategy: t.strategy,
    timestamp: t.timestamp.toISOString(),
    reasoning: t.reasoning,
  })));
});

// POST /api/simulator/run
router.post("/run", async (req, res) => {
  const { symbol, quantity: reqQty } = req.body as { symbol: string; quantity?: number };
  if (!symbol) return res.status(400).json({ error: "symbol is required" });

  const configs = await db.select().from(agentConfigTable).limit(1);
  const config = configs[0];

  const indicators = getLatestIndicators(symbol);
  const price = getCurrentPrice(symbol);
  const regime = detectRegime(indicators, price);

  let strategy: string;
  let autoNote: string | null;
  if ((config?.strategy ?? "momentum") === "auto") {
    const picked = await pickStrategyForContext(symbol, regime, "paper");
    strategy = picked.strategy; autoNote = picked.rationale;
  } else {
    const r = await resolveStrategy(config?.strategy ?? undefined, "paper");
    strategy = r.strategy; autoNote = r.autoNote;
  }

  let signal: "BUY" | "SELL" | "HOLD";
  let confidence: number;
  let preMemReasoning: string[];
  let modelMeta: ModelMeta | null = null;
  const externalModelUrl = config?.externalModelUrl;
  if (externalModelUrl) {
    const brainConfig = buildBrainConfig(config ?? null, "paper");
    const result = await callExternalModel(externalModelUrl, symbol, price, indicators, brainConfig);
    if (result) {
      ({ signal, confidence, reasoning: preMemReasoning } = result);
      modelMeta = { entryQuality: result.entryQuality, tradeGrade: result.tradeGrade, positionSize: result.positionSize, takeProfitPct: result.takeProfitPct, stopLossPct: result.stopLossPct };
      preMemReasoning = [`[External Model] ${preMemReasoning[0]}`, ...preMemReasoning.slice(1)];
    } else {
      const fb = generateTradingSignal(symbol, strategy, indicators, price);
      signal = fb.signal; confidence = fb.confidence;
      preMemReasoning = ["[External Model unavailable — using built-in fallback]", ...fb.reasoning];
    }
  } else {
    const baseSig = generateTradingSignal(symbol, strategy, indicators, price);
    signal = baseSig.signal; confidence = baseSig.confidence; preMemReasoning = baseSig.reasoning;
  }
  const graded = applyMiaGrade(signal, preMemReasoning, modelMeta, confidence, config?.minConfidenceToBuyPaper ?? 0);
  signal = graded.signal;
  const sizeMult = graded.sizeMult;
  const adj = await applyMemoryToSignal({ signal, confidence, reasoning: graded.reasoning }, strategy, symbol, regime, "paper");
  signal = adj.signal;
  let reasoning = [`[regime: ${regime}]`, ...adj.reasoning];
  if (autoNote) reasoning = [autoNote, ...reasoning];
  if (signal === "SELL") {
    reasoning = ["[SELL suppressed — agent only exits via stop-loss]", ...reasoning];
    signal = "HOLD";
  }
  // Re-widen `signal` so SELL handling below (kept for completeness in case
  // suppression is ever lifted) still typechecks.
  signal = signal as "BUY" | "SELL" | "HOLD";

  const { getSelectedSymbolsFor } = await import("./market.js");
  const selectedAll = await getSelectedSymbolsFor("paper");
  // Equal-weight divisor uses *eligible* symbols (those passing the rotation
  // gate) rather than the raw watchlist size. When some symbols are on
  // cooldown, the survivors get the full per-slot budget instead of leaving
  // capital idle in the would-be slots of disabled symbols.
  const numSymbols = await countEligible("paper", selectedAll);
  const perSymbolBudget = await getPerSymbolBudget("paper", numSymbols);
  const maxPos = config?.maxPositionSize || 10000;
  const tradeBudget = await computeTradeBudget("paper", config);
  // Per-symbol equal-weight cap is the hard ceiling regardless of % sizing.
  const cappedBudget = tradeBudget !== null
    ? Math.min(tradeBudget, perSymbolBudget)
    : perSymbolBudget;
  const baseAutoQty = cappedBudget > 0
    ? Math.round((cappedBudget / price) * 1e6) / 1e6
    : Math.round(((maxPos * confidence) / price) * 1e6) / 1e6;
  const autoQty = Math.round(baseAutoQty * sizeMult * 1e6) / 1e6;
  if (modelMeta?.positionSize !== null && modelMeta?.positionSize !== undefined && sizeMult > 0 && sizeMult < 1) {
    reasoning = [`[MIA sized to ${(sizeMult * 100).toFixed(0)}% of per-symbol budget]`, ...reasoning];
  }
  let quantity = reqQty ?? Math.max(0.000001, autoQty);

  let pnl: number | null = null;
  let effectiveSignal: "BUY" | "SELL" | "HOLD" = signal;
  let closedPos: { avgCost: number; quantity: number; openedAt: Date; entrySnapshot: Record<string, number | null> | null; entryStrategy: string | null; regimeAtEntry: string | null } | null = null;
  if (signal === "SELL") {
    const positions = await db.select().from(positionsTable)
      .where(and(eq(positionsTable.symbol, symbol), eq(positionsTable.mode, "paper")));
    if (positions[0]) {
      pnl = Math.round((price - positions[0].avgCost) * positions[0].quantity * 100) / 100;
      closedPos = { avgCost: positions[0].avgCost, quantity: positions[0].quantity, openedAt: positions[0].openedAt, entrySnapshot: positions[0].entrySnapshot ?? null, entryStrategy: positions[0].entryStrategy ?? null, regimeAtEntry: positions[0].regimeAtEntry ?? null };
      const _p = positions[0];
      await db.delete(positionsTable)
        .where(and(eq(positionsTable.symbol, symbol), eq(positionsTable.mode, "paper")));
      await recordTradeOutcome({
        symbol, mode: "paper",
        entryPrice: _p.avgCost, exitPrice: price, quantity: _p.quantity,
        openedAt: _p.openedAt,
        mfePrice: _p.mfePrice ?? Math.max(_p.avgCost, price),
        maePrice: _p.maePrice ?? Math.min(_p.avgCost, price),
        regime: _p.regimeAtEntry ?? regime,
        tradeGrade: _p.tradeGrade ?? null,
        exitReason: "agent",
      });
    } else {
      effectiveSignal = "HOLD";
      reasoning = [`No open ${symbol} position to sell — skipping`, ...reasoning];
    }
  } else if (signal === "BUY") {
    const minConf = await getCurrentThreshold("paper");
    if (minConf > 0 && confidence < minConf) {
      effectiveSignal = "HOLD";
      reasoning = [`[Confidence gate: ${confidence.toFixed(2)} < learned threshold ${minConf.toFixed(2)} — entry blocked]`, ...reasoning];
    } else {
      await refreshRotation("paper", selectedAll);
      const allowed = await rotationAllowsEntry("paper", symbol);
      if (!allowed) {
        effectiveSignal = "HOLD";
        reasoning = [`[Asset rotation: ${symbol} not in active rotation set — entry blocked]`, ...reasoning];
      } else {
        const minPwin = await getMinPwinThreshold("paper");
        if (minPwin > 0) {
          const stats = await getRecentSymbolStats("paper", symbol);
          const nextR = await predictNextRegime("paper", regime);
          const { pwin, modelExists } = await predictPwin("paper", {
            regime, strategy, rsi: indicators.rsi, macd: indicators.macd, macdSignal: indicators.macdSignal,
            bollingerUpper: indicators.bollingerUpper, bollingerLower: indicators.bollingerLower, atr: indicators.atr,
            price, recentWinRate: stats.winRate, recentExpectancy: stats.expectancy, lossStreak: stats.lossStreak,
            predictedNextRegime: nextR.predicted,
          });
          if (modelExists && pwin < minPwin) {
            effectiveSignal = "HOLD";
            reasoning = [`[p(win) gate: ${pwin.toFixed(2)} < ${minPwin.toFixed(2)} — entry blocked]`, ...reasoning];
          } else if (modelExists) {
            reasoning = [`[p(win) ${pwin.toFixed(2)} ≥ ${minPwin.toFixed(2)}]`, ...reasoning];
          }
        }
      }
    }
    scheduleThresholdRecompute("paper");
    schedulePwinRetrain("paper");
  }
  if (effectiveSignal === "BUY") {
    const cash = await getAvailablePaperCash();
    const headroomUsd = await getSymbolBuyHeadroomUsd("paper", symbol, numSymbols);
    if (cash <= 0.01) {
      effectiveSignal = "HOLD";
      reasoning = [`Insufficient paper cash ($${cash.toFixed(2)}) — cannot BUY without going negative`, ...reasoning];
    } else if (headroomUsd <= 0.01) {
      effectiveSignal = "HOLD";
      reasoning = [`[Equal-weight cap reached for ${symbol}: position already at its 1/${numSymbols} share of book]`, ...reasoning];
    } else {
      const maxAffordableQty = Math.floor((Math.min(cash, headroomUsd) / price) * 1e6) / 1e6;
      if (maxAffordableQty < quantity) {
        reasoning = [`Trimmed BUY qty from ${quantity} to ${maxAffordableQty} to stay within available cash $${cash.toFixed(2)}`, ...reasoning];
      }
      const finalQty = Math.min(quantity, maxAffordableQty);
      if (finalQty <= 0) {
        effectiveSignal = "HOLD";
        reasoning = [`Cash too low to buy any fractional unit at $${price.toFixed(2)}`, ...reasoning];
      } else {
        const existing = await db.select().from(positionsTable)
          .where(and(eq(positionsTable.symbol, symbol), eq(positionsTable.mode, "paper")));
        if (existing[0]) {
          const totalQty = existing[0].quantity + finalQty;
          const avgCost = (existing[0].quantity * existing[0].avgCost + finalQty * price) / totalQty;
          await db.update(positionsTable).set({ quantity: totalQty, avgCost })
            .where(and(eq(positionsTable.symbol, symbol), eq(positionsTable.mode, "paper")));
        } else {
          let tpOv: number | null = null;
          let slOv: number | null = null;
          // Brain-provided tp/sl take priority over adaptive/learned values.
          if (modelMeta?.takeProfitPct !== null && modelMeta?.takeProfitPct !== undefined) tpOv = modelMeta.takeProfitPct;
          if (modelMeta?.stopLossPct !== null && modelMeta?.stopLossPct !== undefined) slOv = modelMeta.stopLossPct;
          if (tpOv !== null || slOv !== null) {
            reasoning = [`[Brain TP/SL: TP ${tpOv?.toFixed(2) ?? "—"}% / SL ${slOv?.toFixed(2) ?? "—"}%]`, ...reasoning];
          } else if (config?.adaptiveTpSl) {
            const learned = await getOptimalTpSl(modelMeta?.tradeGrade ?? null, regime);
            tpOv = learned.tp; slOv = learned.sl;
            reasoning = [`[Adaptive TP/SL ${learned.source}: TP ${learned.tp}% / SL ${learned.sl}% (${learned.samples} samples, ${regime})]`, ...reasoning];
          }
          await db.insert(positionsTable).values({
            symbol, quantity: finalQty, avgCost: price, mode: "paper",
            tpPercentOverride: tpOv,
            slPercentOverride: slOv,
            tradeGrade: modelMeta?.tradeGrade ?? null,
            mfePrice: price, maePrice: price, regimeAtEntry: regime,
            entrySnapshot: makeEntrySnapshot(indicators),
            entryStrategy: strategy,
          });
        }
        quantity = finalQty;
      }
    }
  }

  const [trade] = await db.insert(tradesTable).values({
    symbol,
    action: effectiveSignal,
    quantity: effectiveSignal === "HOLD" ? 0 : quantity,
    price,
    confidence,
    pnl,
    strategy,
    reasoning: "[PAPER] " + reasoning.join(" | "),
    mode: "paper",
  }).returning();

  if (effectiveSignal === "SELL" && closedPos && pnl !== null) {
    const holdSeconds = Math.max(0, Math.floor((Date.now() - new Date(closedPos.openedAt).getTime()) / 1000));
    try {
      await recordOutcome({
        symbol, strategy: closedPos.entryStrategy ?? strategy, mode: "paper",
        entryPrice: closedPos.avgCost, exitPrice: price, quantity: closedPos.quantity,
        pnl, regime: coerceRegime(closedPos.regimeAtEntry ?? regime),
        indicators: snapshotToIndicators(closedPos.entrySnapshot, indicators), holdSeconds,
      });
    } catch {}
  }

  return res.json({
    tradeId: `SIM-${String(trade.id).padStart(6, "0")}`,
    symbol: trade.symbol,
    action: trade.action,
    quantity: trade.quantity,
    price: trade.price,
    confidence: trade.confidence,
    reasoning: ["[PAPER] ", ...reasoning],
    timestamp: trade.timestamp.toISOString(),
    pnl: trade.pnl ?? null,
  });
});

// POST /api/simulator/stop  (graceful simulator shutdown — closes all open paper positions)
router.post("/stop", async (_req, res) => {
  const result = startGracefulShutdown("paper");
  return res.json({ ...result, state: getShutdownState("paper") });
});

// GET /api/simulator/stop/status
router.get("/stop/status", async (_req, res) => {
  return res.json(getShutdownState("paper"));
});

// POST /api/simulator/run-all  (run paper agent on all selected symbols)
router.post("/run-all", async (req, res) => {
  const configs = await db.select().from(agentConfigTable).limit(1);
  const config = configs[0];
  const { strategy: globalFallbackStrategy, autoNote: globalAutoNote } = await resolveStrategy(config?.strategy ?? undefined, "paper");
  const useContextStrategy = (config?.strategy ?? "momentum") === "auto";
  const maxPos = config?.maxPositionSize || 10000;
  const { getSelectedSymbolsFor: _gss } = await import("./market.js");
  const selected = await _gss("paper");
  const cap = Math.max(1, Math.min(6, config?.maxConcurrentTrades ?? 6));
  const initialPool = selected.length > 0 ? selected : ["AAPL", "TSLA", "NVDA", "MSFT", "SPY"];
  // Auto-swap: drop disabled symbols from the watchlist and pull in the best
  // candidates from the broader universe (mirror of the live flow).
  let activePool = initialPool;
  try {
    const universe = (await import("../lib/trading-engine.js")).getAllSymbols().map((s) => s.symbol);
    const swap = await autoSwapWatchlist("paper", initialPool, universe, 6);
    if (swap.updated) activePool = swap.newSelection;
  } catch (e) {
    logger.warn({ err: e }, "auto-swap (paper) failed");
  }
  const symbols = activePool.slice(0, cap);
  const takeProfitPct = config?.takeProfitPercent ?? null;
  const stopLossPct = config?.stopLossPercent ?? null;
  // Refresh rotation snapshot once for the whole sweep so multi-symbol BUY gating uses fresh data.
  await refreshRotation("paper", activePool);

  const trades = [];

  // Risk-management sweep: check TP/SL on EVERY open paper position, regardless of selection / cap
  const allHeld = await db.select().from(positionsTable).where(eq(positionsTable.mode, "paper"));
  const tpSlClosed = new Set<string>();
  const sweepStrategy = useContextStrategy ? "auto" : globalFallbackStrategy;
  for (const pos of allHeld) {
    if (pos.avgCost <= 0) continue;
    const price = getCurrentPrice(pos.symbol);
    const pnlPct = ((price - pos.avgCost) / pos.avgCost) * 100;

    // MFE/MAE update
    const newMfe = Math.max(pos.mfePrice ?? pos.avgCost, price);
    const newMae = Math.min(pos.maePrice ?? pos.avgCost, price);
    if (newMfe !== pos.mfePrice || newMae !== pos.maePrice) {
      try {
        await db.update(positionsTable)
          .set({ mfePrice: newMfe, maePrice: newMae })
          .where(and(eq(positionsTable.symbol, pos.symbol), eq(positionsTable.mode, "paper")));
        pos.mfePrice = newMfe; pos.maePrice = newMae;
      } catch {}
    }

    // Per-position TP/SL overrides win
    const effTp = pos.tpPercentOverride ?? takeProfitPct;
    const effSl = pos.slPercentOverride ?? stopLossPct;
    let triggerReason: string | null = null;
    if (effTp !== null && pnlPct >= effTp) {
      triggerReason = `Take-profit hit: PnL ${pnlPct.toFixed(2)}% ≥ target ${effTp}% — closing position`;
    } else if (effSl !== null && pnlPct <= -effSl) {
      triggerReason = `Stop-loss hit: PnL ${pnlPct.toFixed(2)}% ≤ -${effSl}% — closing position`;
    }
    if (!triggerReason) continue;

    const pnl = Math.round((price - pos.avgCost) * pos.quantity * 100) / 100;
    await db.delete(positionsTable)
      .where(and(eq(positionsTable.symbol, pos.symbol), eq(positionsTable.mode, "paper")));

    const sweepInd = getLatestIndicators(pos.symbol);
    const sweepRegime = detectRegime(sweepInd, price);
    const [trade] = await db.insert(tradesTable).values({
      symbol: pos.symbol,
      action: "SELL",
      quantity: pos.quantity,
      price,
      confidence: 1,
      pnl,
      strategy: sweepStrategy === "auto" ? globalFallbackStrategy : sweepStrategy,
      reasoning: "[PAPER] " + triggerReason,
      mode: "paper",
    }).returning();

    if (pnl > 0) {
      await db.insert(securedEarningsTable).values({
        mode: "paper", amount: pnl, symbol: pos.symbol,
        source: triggerReason.startsWith("Take-profit") ? "take-profit" : "stop-loss",
        tradeId: trade.id,
      });
    }
    try {
      const holdSecondsTpSl = Math.max(0, Math.floor((Date.now() - new Date(pos.openedAt).getTime()) / 1000));
      await recordOutcome({
        symbol: pos.symbol, strategy: pos.entryStrategy ?? trade.strategy, mode: "paper",
        entryPrice: pos.avgCost, exitPrice: price, quantity: pos.quantity,
        pnl, regime: coerceRegime(pos.regimeAtEntry ?? sweepRegime),
        indicators: snapshotToIndicators(pos.entrySnapshot ?? null, sweepInd), holdSeconds: holdSecondsTpSl,
      });
    } catch {}
    try {
      await recordTradeOutcome({
        symbol: pos.symbol, mode: "paper",
        entryPrice: pos.avgCost, exitPrice: price, quantity: pos.quantity,
        openedAt: pos.openedAt,
        mfePrice: pos.mfePrice, maePrice: pos.maePrice,
        regime: pos.regimeAtEntry ?? sweepRegime,
        tradeGrade: pos.tradeGrade ?? null,
        exitReason: triggerReason.startsWith("Take-profit") ? "take-profit" : "stop-loss",
      });
    } catch {}

    tpSlClosed.add(pos.symbol);
    trades.push({
      tradeId: `SIM-${String(trade.id).padStart(6, "0")}`,
      symbol: trade.symbol,
      action: trade.action,
      quantity: trade.quantity,
      price: trade.price,
      confidence: trade.confidence,
      reasoning: ["[PAPER] ", triggerReason],
      timestamp: trade.timestamp.toISOString(),
      pnl: trade.pnl ?? null,
    });
  }

  for (const symbol of symbols) {
    if (tpSlClosed.has(symbol)) continue;
    const indicators = getLatestIndicators(symbol);
    const price = getCurrentPrice(symbol);
    const regime = detectRegime(indicators, price);

    let strategy: string;
    let perSymbolNote: string | null = null;
    if (useContextStrategy) {
      const picked = await pickStrategyForContext(symbol, regime, "paper");
      strategy = picked.strategy; perSymbolNote = picked.rationale;
    } else {
      strategy = globalFallbackStrategy;
    }

    let signal: "BUY" | "SELL" | "HOLD";
    let confidence: number;
    let preMemReasoning: string[];
    let modelMeta: ModelMeta | null = null;
    const externalModelUrl = config?.externalModelUrl;
    if (externalModelUrl) {
      const brainConfig = buildBrainConfig(config ?? null, "paper");
      const result = await callExternalModel(externalModelUrl, symbol, price, indicators, brainConfig);
      if (result) {
        ({ signal, confidence, reasoning: preMemReasoning } = result);
        modelMeta = { entryQuality: result.entryQuality, tradeGrade: result.tradeGrade, positionSize: result.positionSize, takeProfitPct: result.takeProfitPct, stopLossPct: result.stopLossPct };
        preMemReasoning = [`[External Model] ${preMemReasoning[0]}`, ...preMemReasoning.slice(1)];
      } else {
        const fb = generateTradingSignal(symbol, strategy, indicators, price);
        signal = fb.signal; confidence = fb.confidence;
        preMemReasoning = ["[External Model unavailable — using built-in fallback]", ...fb.reasoning];
      }
    } else {
      const baseSig = generateTradingSignal(symbol, strategy, indicators, price);
      signal = baseSig.signal; confidence = baseSig.confidence; preMemReasoning = baseSig.reasoning;
    }
    const graded = applyMiaGrade(signal, preMemReasoning, modelMeta, confidence, config?.minConfidenceToBuyPaper ?? 0);
    signal = graded.signal;
    const sizeMult = graded.sizeMult;
    const adj = await applyMemoryToSignal({ signal, confidence, reasoning: graded.reasoning }, strategy, symbol, regime, "paper");
    signal = adj.signal;
    let reasoning: string[] = [`[regime: ${regime}]`, ...adj.reasoning];
    if (perSymbolNote) reasoning = [perSymbolNote, ...reasoning];
    else if (globalAutoNote) reasoning = [globalAutoNote, ...reasoning];
    if (signal === "SELL") {
      reasoning = ["[SELL suppressed — agent only exits via stop-loss]", ...reasoning];
      signal = "HOLD";
    }
    // Re-widen `signal` so SELL handling below (kept for completeness in case
    // suppression is ever lifted) still typechecks.
    signal = signal as "BUY" | "SELL" | "HOLD";

    const baseBudget = await computeTradeBudget("paper", config);
    // Even-split divisor uses *eligible* (rotation-allowed) count so cooldowns
    // don't strand capital. If 6 selected but only 3 eligible, each of the 3
    // gets 1/3 of the budget rather than 1/6.
    const evenSplit = await countEligible("paper", symbols);
    const tradeBudget = baseBudget !== null ? baseBudget / evenSplit : null;
    const baseAutoQty = tradeBudget !== null
      ? Math.round((tradeBudget / price) * 1e6) / 1e6
      : Math.round(((maxPos * confidence) / evenSplit / price) * 1e6) / 1e6;
    const autoQty = Math.round(baseAutoQty * sizeMult * 1e6) / 1e6;
    if (tradeBudget !== null && evenSplit > 1) {
      reasoning = [`[Even split: budget ÷ ${evenSplit} eligible symbol${evenSplit === 1 ? "" : "s"}]`, ...reasoning];
    }
    if (modelMeta?.positionSize !== null && modelMeta?.positionSize !== undefined && sizeMult > 0 && sizeMult < 1) {
      reasoning = [`[MIA sized to ${(sizeMult * 100).toFixed(0)}% of per-symbol budget]`, ...reasoning];
    }
    let quantity = Math.max(0.000001, autoQty);

    let pnl: number | null = null;
    let effectiveSignal: "BUY" | "SELL" | "HOLD" = signal;
    let closedPos: { avgCost: number; quantity: number; openedAt: Date; entrySnapshot: Record<string, number | null> | null; entryStrategy: string | null; regimeAtEntry: string | null } | null = null;
    if (signal === "SELL") {
      const positions = await db.select().from(positionsTable)
        .where(and(eq(positionsTable.symbol, symbol), eq(positionsTable.mode, "paper")));
      if (positions[0]) {
        pnl = Math.round((price - positions[0].avgCost) * positions[0].quantity * 100) / 100;
        closedPos = { avgCost: positions[0].avgCost, quantity: positions[0].quantity, openedAt: positions[0].openedAt, entrySnapshot: positions[0].entrySnapshot ?? null, entryStrategy: positions[0].entryStrategy ?? null, regimeAtEntry: positions[0].regimeAtEntry ?? null };
        const _p = positions[0];
        await db.delete(positionsTable)
          .where(and(eq(positionsTable.symbol, symbol), eq(positionsTable.mode, "paper")));
        try {
          await recordTradeOutcome({
            symbol, mode: "paper",
            entryPrice: _p.avgCost, exitPrice: price, quantity: _p.quantity,
            openedAt: _p.openedAt,
            mfePrice: _p.mfePrice, maePrice: _p.maePrice,
            regime: _p.regimeAtEntry ?? regime,
            tradeGrade: _p.tradeGrade ?? null,
            exitReason: "agent-sell",
          });
        } catch {}
      } else {
        effectiveSignal = "HOLD";
        reasoning = [`No open ${symbol} position to sell — skipping`, ...reasoning];
      }
    } else if (signal === "BUY") {
      const minConf = await getCurrentThreshold("paper");
      if (minConf > 0 && confidence < minConf) {
        effectiveSignal = "HOLD";
        reasoning = [`[Confidence gate: ${confidence.toFixed(2)} < learned threshold ${minConf.toFixed(2)} — entry blocked]`, ...reasoning];
      } else {
        const allowed = await rotationAllowsEntry("paper", symbol);
        if (!allowed) {
          effectiveSignal = "HOLD";
          reasoning = [`[Asset rotation: ${symbol} not in active rotation set — entry blocked]`, ...reasoning];
        } else {
          const minPwin = await getMinPwinThreshold("paper");
          if (minPwin > 0) {
            const stats = await getRecentSymbolStats("paper", symbol);
            const nextR = await predictNextRegime("paper", regime);
            const { pwin, modelExists } = await predictPwin("paper", {
              regime, strategy, rsi: indicators.rsi, macd: indicators.macd, macdSignal: indicators.macdSignal,
              bollingerUpper: indicators.bollingerUpper, bollingerLower: indicators.bollingerLower, atr: indicators.atr,
              price, recentWinRate: stats.winRate, recentExpectancy: stats.expectancy, lossStreak: stats.lossStreak,
              predictedNextRegime: nextR.predicted,
            });
            if (modelExists && pwin < minPwin) {
              effectiveSignal = "HOLD";
              reasoning = [`[p(win) gate: ${pwin.toFixed(2)} < ${minPwin.toFixed(2)} — entry blocked]`, ...reasoning];
            } else if (modelExists) {
              reasoning = [`[p(win) ${pwin.toFixed(2)} ≥ ${minPwin.toFixed(2)}]`, ...reasoning];
            }
          }
        }
      }
      scheduleThresholdRecompute("paper");
      schedulePwinRetrain("paper");
    }
    if (effectiveSignal === "BUY") {
      const HOLD_LOCK_MS = 5 * 60 * 1000;
      const existing = await db.select().from(positionsTable)
        .where(and(eq(positionsTable.symbol, symbol), eq(positionsTable.mode, "paper")));
      const heldForMs = existing[0] ? Date.now() - new Date(existing[0].openedAt).getTime() : 0;
      const headroomUsd = await getSymbolBuyHeadroomUsd("paper", symbol, evenSplit);
      if (existing[0] && heldForMs >= HOLD_LOCK_MS) {
        effectiveSignal = "HOLD";
        reasoning = [`[Holding ${symbol} for ${Math.floor(heldForMs / 60000)}m — locked: no more BUYs until TP/SL closes the position]`, ...reasoning];
      } else if (headroomUsd <= 0.01) {
        effectiveSignal = "HOLD";
        reasoning = [`[Equal-weight cap reached for ${symbol}: position already at its 1/${evenSplit} share of book]`, ...reasoning];
      } else {
        const cash = await getAvailablePaperCash();
        if (cash <= 0.01) {
          effectiveSignal = "HOLD";
          reasoning = [`Insufficient paper cash ($${cash.toFixed(2)}) — cannot BUY without going negative`, ...reasoning];
        } else {
          const maxAffordableQty = Math.floor((Math.min(cash, headroomUsd) / price) * 1e6) / 1e6;
          const cappedQty = Math.min(quantity, maxAffordableQty);
          if (cappedQty <= 0) {
            effectiveSignal = "HOLD";
            reasoning = [`Cash too low to buy any fractional unit at $${price.toFixed(2)}`, ...reasoning];
          } else {
            if (cappedQty < quantity) {
              reasoning = [`Trimmed BUY qty from ${quantity} to ${cappedQty} (cash $${cash.toFixed(2)} / equal-weight headroom $${headroomUsd.toFixed(2)})`, ...reasoning];
            }
            quantity = cappedQty;
            if (existing[0]) {
              const totalQty = existing[0].quantity + cappedQty;
              const avgCost = (existing[0].quantity * existing[0].avgCost + cappedQty * price) / totalQty;
              await db.update(positionsTable).set({ quantity: totalQty, avgCost })
                .where(and(eq(positionsTable.symbol, symbol), eq(positionsTable.mode, "paper")));
            } else {
              let tpOv: number | null = null;
              let slOv: number | null = null;
              let tpSlSource = "default";
              if (config?.adaptiveTpSl) {
                const learned = await getOptimalTpSl(modelMeta?.tradeGrade ?? null, regime);
                tpOv = learned.tp; slOv = learned.sl;
                tpSlSource = `adaptive ${learned.source}`;
                reasoning = [`[Adaptive TP/SL ${learned.source}: TP ${learned.tp}% / SL ${learned.sl}% (${learned.samples} samples, ${regime})]`, ...reasoning];
              }
              if (modelMeta?.takeProfitPct !== null && modelMeta?.takeProfitPct !== undefined) tpOv = modelMeta.takeProfitPct;
              if (modelMeta?.stopLossPct !== null && modelMeta?.stopLossPct !== undefined) slOv = modelMeta.stopLossPct;
              if ((modelMeta?.takeProfitPct ?? null) !== null || (modelMeta?.stopLossPct ?? null) !== null) {
                reasoning = [`[Brain TP/SL: TP ${modelMeta?.takeProfitPct ?? "?"}% / SL ${modelMeta?.stopLossPct ?? "?"}% — overriding ${tpSlSource}]`, ...reasoning];
              }
              await db.insert(positionsTable).values({
                symbol, quantity: cappedQty, avgCost: price, mode: "paper",
                tpPercentOverride: tpOv,
                slPercentOverride: slOv,
                tradeGrade: modelMeta?.tradeGrade ?? null,
                mfePrice: price, maePrice: price, regimeAtEntry: regime,
                entrySnapshot: makeEntrySnapshot(indicators),
                entryStrategy: strategy,
              });
            }
          }
        }
      }
    }

    const [trade] = await db.insert(tradesTable).values({
      symbol, action: effectiveSignal,
      quantity: effectiveSignal === "HOLD" ? 0 : quantity,
      price, confidence, pnl, strategy,
      reasoning: "[PAPER] " + reasoning.join(" | "),
      mode: "paper",
    }).returning();

    if (effectiveSignal === "SELL" && pnl !== null && pnl > 0) {
      await db.insert(securedEarningsTable).values({
        mode: "paper", amount: pnl, symbol, source: "agent-sell", tradeId: trade.id,
      });
    }
    if (effectiveSignal === "SELL" && closedPos && pnl !== null) {
      const holdSeconds = Math.max(0, Math.floor((Date.now() - new Date(closedPos.openedAt).getTime()) / 1000));
      try {
        await recordOutcome({
          symbol, strategy: closedPos.entryStrategy ?? strategy, mode: "paper",
          entryPrice: closedPos.avgCost, exitPrice: price, quantity: closedPos.quantity,
          pnl, regime: coerceRegime(closedPos.regimeAtEntry ?? regime),
          indicators: snapshotToIndicators(closedPos.entrySnapshot, indicators), holdSeconds,
        });
      } catch {}
    }

    trades.push({
      tradeId: `SIM-${String(trade.id).padStart(6, "0")}`,
      symbol: trade.symbol, action: trade.action,
      quantity: trade.quantity, price: trade.price,
      confidence: trade.confidence,
      reasoning: ["[PAPER] ", ...reasoning],
      timestamp: trade.timestamp.toISOString(),
      pnl: trade.pnl ?? null,
    });
  }

  return res.json({ symbols, trades, executed: trades.filter(t => t.action !== "HOLD").length });
});

// POST /api/simulator/sell — manual sell of a paper position
router.post("/sell", async (req, res) => {
  const { symbol, quantity } = req.body as { symbol?: string; quantity?: number };
  if (!symbol || typeof symbol !== "string") {
    return res.status(400).json({ error: "symbol is required" });
  }
  const qty = typeof quantity === "number" ? quantity : Number(quantity);
  if (!Number.isFinite(qty) || qty <= 0) {
    return res.status(400).json({ error: "quantity must be a positive number" });
  }

  const positions = await db.select().from(positionsTable)
    .where(and(eq(positionsTable.symbol, symbol), eq(positionsTable.mode, "paper")));
  const position = positions[0];
  if (!position) {
    return res.status(404).json({ error: `No paper position for ${symbol}` });
  }
  if (qty > position.quantity) {
    return res.status(400).json({ error: `Quantity (${qty}) exceeds holding (${position.quantity})` });
  }

  const price = getCurrentPrice(symbol);
  const sellQty = Math.min(position.quantity, Math.round(qty * 1e8) / 1e8);
  const pnl = Math.round((price - position.avgCost) * sellQty * 100) / 100;

  if (sellQty >= position.quantity) {
    await db.delete(positionsTable)
      .where(and(eq(positionsTable.symbol, symbol), eq(positionsTable.mode, "paper")));
    try {
      await recordTradeOutcome({
        symbol, mode: "paper",
        entryPrice: position.avgCost, exitPrice: price, quantity: sellQty,
        openedAt: position.openedAt,
        mfePrice: position.mfePrice, maePrice: position.maePrice,
        regime: position.regimeAtEntry ?? "unknown",
        tradeGrade: position.tradeGrade ?? null,
        exitReason: "manual-sell",
      });
    } catch {}
  } else {
    await db.update(positionsTable)
      .set({ quantity: position.quantity - sellQty })
      .where(and(eq(positionsTable.symbol, symbol), eq(positionsTable.mode, "paper")));
  }

  const [trade] = await db.insert(tradesTable).values({
    symbol,
    action: "SELL",
    quantity: sellQty,
    price,
    confidence: 1,
    pnl,
    strategy: "manual",
    reasoning: `[PAPER MANUAL] User sold ${sellQty} ${symbol} @ ${price}`,
    mode: "paper",
  }).returning();

  if (pnl > 0) {
    await db.insert(securedEarningsTable).values({
      mode: "paper", amount: pnl, symbol, source: "manual-sell", tradeId: trade.id,
    });
  }

  try {
    const indicators = getLatestIndicators(symbol);
    const regime = detectRegime(indicators, price);
    const holdSeconds = Math.max(0, Math.floor((Date.now() - new Date(position.openedAt).getTime()) / 1000));
    await recordOutcome({
      symbol, strategy: position.entryStrategy ?? "manual", mode: "paper",
      entryPrice: position.avgCost, exitPrice: price, quantity: sellQty,
      pnl, regime: coerceRegime(position.regimeAtEntry ?? regime),
      indicators: snapshotToIndicators(position.entrySnapshot ?? null, indicators), holdSeconds,
    });
  } catch {}

  return res.json({
    tradeId: `SIM-${String(trade.id).padStart(6, "0")}`,
    symbol: trade.symbol,
    action: trade.action,
    quantity: trade.quantity,
    price: trade.price,
    confidence: trade.confidence,
    reasoning: [trade.reasoning ?? ""],
    timestamp: trade.timestamp.toISOString(),
    pnl: trade.pnl ?? null,
  });
});

// POST /api/simulator/reset — wipe all paper trades, positions, and secured earnings
router.post("/reset", async (_req, res) => {
  await db.delete(tradesTable).where(eq(tradesTable.mode, "paper"));
  await db.delete(positionsTable).where(eq(positionsTable.mode, "paper"));
  await db.delete(securedEarningsTable).where(eq(securedEarningsTable.mode, "paper"));
  const configs = await db.select().from(agentConfigTable).limit(1);
  if (configs[0]) {
    await db.update(agentConfigTable)
      .set({ paperCashAdjustment: 0, updatedAt: new Date() })
      .where(eq(agentConfigTable.id, configs[0].id));
  }
  return res.json({
    success: true,
    message: `Paper portfolio reset. Cash restored to exactly £${PAPER_INITIAL_GBP}.`,
    cashBalance: await getPaperInitialCashUsd(),
  });
});

export default router;
