import { Router } from "express";
import { logger } from "../lib/logger.js";
import { db } from "@workspace/db";
import {
  agentConfigTable,
  tradesTable,
  positionsTable,
  portfolioSnapshotsTable,
  securedEarningsTable,
} from "@workspace/db";
import { eq, desc, sql, and, isNotNull } from "drizzle-orm";
import { resolveStrategy } from "../lib/strategy-picker.js";
import { detectRegime, pickStrategyForContext, applyMemoryToSignal, recordOutcome, coerceRegime } from "../lib/self-learning.js";
import { computeTradeBudget, getSymbolBuyHeadroomUsd, getPerSymbolBudget } from "../lib/trade-budget.js";
import { startGracefulShutdown, getShutdownState } from "../lib/graceful-shutdown.js";
import { adaptiveTpSlForGrade } from "../lib/adaptive-tp-sl.js";
import { getOptimalTpSl } from "../lib/exit-optimizer.js";
import { invalidateLearningFlags } from "../lib/learning-control.js";
import { getCurrentThreshold, scheduleThresholdRecompute } from "../lib/threshold-optimizer.js";
import { recordTradeOutcome } from "../lib/exit-outcomes.js";
import { rotationAllowsEntry, maybeRefresh as refreshRotation, autoSwapWatchlist, countEligible } from "../lib/asset-rotation.js";
import { previewRiskMonitorTrigger } from "../lib/risk-monitor.js";
import { getMinPwinThreshold, predictPwin, schedulePwinRetrain, getRecentSymbolStats, makeEntrySnapshot, snapshotToIndicators } from "../lib/pwin-model.js";
import { predictNextRegime } from "../lib/regime-predictor.js";
import {
  callExternalModel,
  applyMiaGrade,
  type ModelMeta,
  type TradeGrade,
} from "../lib/external-model.js";
import { buildBrainConfig } from "../lib/agent-config.js";
import {
  generateCandles,
  getLatestIndicators,
  generateTradingSignal,
  getCurrentPrice,
  getAllSymbols,
} from "../lib/trading-engine.js";

const router = Router();

type RiskTolerance = "low" | "medium" | "high";

/**
 * Resolve the risk tolerance to a concrete level + size multiplier.
 *
 * - Fixed: low/medium/high → 0.5×/1.0×/1.25× per-symbol budget.
 * - Auto: examines the last 20 closed trades for this mode and picks:
 *     • low    if win-rate < 40% OR cumulative PnL < 0 (with ≥5 samples)
 *     • high   if win-rate ≥ 65% AND cumulative PnL > 0 (with ≥5 samples)
 *     • medium otherwise
 *   Until enough closed trades exist (<5) the agent stays at medium.
 */
async function resolveRiskTolerance(
  raw: string | null | undefined,
  mode: "live" | "paper",
): Promise<{ tolerance: RiskTolerance; sizeMult: number; note: string | null }> {
  const fixed: RiskTolerance | null =
    raw === "low" || raw === "medium" || raw === "high" ? raw : null;
  if (fixed) {
    const mult = fixed === "low" ? 0.5 : fixed === "high" ? 1.25 : 1.0;
    return { tolerance: fixed, sizeMult: mult, note: null };
  }
  const recent = await db.select().from(tradesTable)
    .where(and(eq(tradesTable.mode, mode), isNotNull(tradesTable.pnl)))
    .orderBy(desc(tradesTable.timestamp))
    .limit(20);
  const samples = recent.length;
  const wins = recent.filter(t => (t.pnl ?? 0) > 0).length;
  const losses = samples - wins;
  const winRate = samples > 0 ? wins / samples : 0.5;
  const totalPnl = recent.reduce((s, t) => s + (t.pnl ?? 0), 0);
  let tolerance: RiskTolerance;
  if (samples < 5) tolerance = "medium";
  else if (winRate < 0.4 || totalPnl < 0) tolerance = "low";
  else if (winRate >= 0.65 && totalPnl > 0) tolerance = "high";
  else tolerance = "medium";
  const mult = tolerance === "low" ? 0.5 : tolerance === "high" ? 1.25 : 1.0;
  const note = `[Auto risk → ${tolerance} (last ${samples}: ${wins}W/${losses}L, PnL ${totalPnl >= 0 ? "+" : ""}${totalPnl.toFixed(2)} → size ×${mult})]`;
  return { tolerance, sizeMult: mult, note };
}

// GET /api/trading/signal
router.get("/signal", async (req, res) => {
  const { symbol } = req.query as { symbol: string };
  if (!symbol) return res.status(400).json({ error: "symbol is required" });

  const config = await db.select().from(agentConfigTable).limit(1);
  const strategy = config[0]?.strategy || "momentum";
  const externalModelUrl = config[0]?.externalModelUrl;

  const indicators = getLatestIndicators(symbol);
  const price = getCurrentPrice(symbol);

  let signal: "BUY" | "SELL" | "HOLD";
  let confidence: number;
  let reasoning: string[];
  let entryQuality: number | null = null;
  let tradeGrade: TradeGrade | null = null;
  let positionSize: number | null = null;

  if (externalModelUrl) {
    const brainConfig = buildBrainConfig(config[0] ?? null, "live");
    const result = await callExternalModel(externalModelUrl, symbol, price, indicators, brainConfig);
    if (result) {
      ({ signal, confidence, reasoning, entryQuality, tradeGrade, positionSize } = result);
      reasoning = [`[External Model] ${reasoning[0]}`, ...reasoning.slice(1)];
    } else {
      const fallback = generateTradingSignal(symbol, strategy, indicators, price);
      signal = fallback.signal;
      confidence = fallback.confidence;
      reasoning = ["[External Model unavailable — using built-in fallback]", ...fallback.reasoning];
    }
  } else {
    ({ signal, confidence, reasoning } = generateTradingSignal(symbol, strategy, indicators, price));
  }

  return res.json({
    symbol,
    signal,
    confidence,
    entryQuality,
    tradeGrade,
    positionSize,
    price,
    reasoning,
    indicators,
    timestamp: new Date().toISOString(),
  });
});

// Core inspection routine — produces the same payload the GET /inspect-signal
// endpoint returns, but as a plain function so the batch endpoint can call it
// once per symbol and aggregate partial results without a second HTTP hop.
async function inspectSignal(symbol: string, mode: "live" | "paper") {
  const configs = await db.select().from(agentConfigTable).limit(1);
  const config = configs[0];
  const externalModelUrl = config?.externalModelUrl;

  const indicators = getLatestIndicators(symbol);
  const price = getCurrentPrice(symbol);
  const regime = detectRegime(indicators, price);

  let strategy: string;
  let autoNote: string | null;
  if ((config?.strategy ?? "momentum") === "auto") {
    const picked = await pickStrategyForContext(symbol, regime, mode);
    strategy = picked.strategy; autoNote = picked.rationale;
  } else {
    const r = await resolveStrategy(config?.strategy ?? undefined, mode);
    strategy = r.strategy; autoNote = r.autoNote;
  }

  let signal: "BUY" | "SELL" | "HOLD";
  let confidence: number;
  let reasoning: string[];
  let modelMeta: ModelMeta | null = null;
  let entryQuality: number | null = null;
  let tradeGrade: TradeGrade | null = null;
  let positionSize: number | null = null;

  if (externalModelUrl) {
    const brainConfig = buildBrainConfig(config ?? null, mode);
    const result = await callExternalModel(externalModelUrl, symbol, price, indicators, brainConfig);
    if (result) {
      ({ signal, confidence, reasoning } = result);
      modelMeta = { entryQuality: result.entryQuality, tradeGrade: result.tradeGrade, positionSize: result.positionSize, takeProfitPct: result.takeProfitPct, stopLossPct: result.stopLossPct };
      entryQuality = result.entryQuality;
      tradeGrade = result.tradeGrade;
      positionSize = result.positionSize;
      reasoning = [`[External Model] ${reasoning[0]}`, ...reasoning.slice(1)];
    } else {
      const fb = generateTradingSignal(symbol, strategy, indicators, price);
      signal = fb.signal; confidence = fb.confidence;
      reasoning = ["[External Model unavailable — using built-in fallback]", ...fb.reasoning];
    }
  } else {
    ({ signal, confidence, reasoning } = generateTradingSignal(symbol, strategy, indicators, price));
  }

  const minConfForGrade = (mode === "live" ? config?.minConfidenceToBuyLive : config?.minConfidenceToBuyPaper) ?? 0;
  const graded = applyMiaGrade(signal, reasoning, modelMeta, confidence, minConfForGrade);
  signal = graded.signal; reasoning = graded.reasoning;
  const risk = await resolveRiskTolerance(config?.riskTolerance, mode);
  if (risk.note) reasoning = [risk.note, ...reasoning];
  const adj = await applyMemoryToSignal({ signal, confidence, reasoning }, strategy, symbol, regime, mode);
  signal = adj.signal; confidence = adj.confidence;
  reasoning = [`[regime: ${regime}]`, ...adj.reasoning];
  if (autoNote) reasoning = [autoNote, ...reasoning];

  const nextR = await predictNextRegime(mode, regime);
  const stats = await getRecentSymbolStats(mode, symbol);
  const { pwin, modelExists: pwinExists } = await predictPwin(mode, {
    regime, strategy, rsi: indicators.rsi, macd: indicators.macd, macdSignal: indicators.macdSignal,
    bollingerUpper: indicators.bollingerUpper, bollingerLower: indicators.bollingerLower, atr: indicators.atr,
    price, recentWinRate: stats.winRate, recentExpectancy: stats.expectancy, lossStreak: stats.lossStreak,
    predictedNextRegime: nextR.predicted,
  });

  type GateStatus = "pass" | "block" | "n/a";
  const gates: { name: string; status: GateStatus; detail: string }[] = [];

  // Risk-monitor preview: would the smart-exit rules close any open position
  // for this symbol right now? This matters regardless of the entry signal —
  // it tells the user if the agent is about to flip out of a position.
  const heldNow = await db.select().from(positionsTable)
    .where(and(eq(positionsTable.symbol, symbol), eq(positionsTable.mode, mode)));
  const heldPos = heldNow[0];
  let riskMonitorGate: { name: string; status: "pass" | "block" | "n/a"; detail: string };
  if (heldPos) {
    const effTp = heldPos.tpPercentOverride ?? config?.takeProfitPercent ?? null;
    const effSl = heldPos.slPercentOverride ?? config?.stopLossPercent ?? null;
    const preview = previewRiskMonitorTrigger(mode, {
      symbol: heldPos.symbol, openedAt: heldPos.openedAt, avgCost: heldPos.avgCost, quantity: heldPos.quantity,
    }, effTp, effSl);
    if (preview.reason) {
      riskMonitorGate = { name: "Risk monitor", status: "block",
        detail: `would close existing position now — ${preview.reason}` };
    } else {
      riskMonitorGate = { name: "Risk monitor", status: "pass",
        detail: `position OK (PnL ${preview.pnlPct.toFixed(2)}%, no exit rule fired)` };
    }
  } else {
    riskMonitorGate = { name: "Risk monitor", status: "n/a", detail: "no open position to monitor" };
  }

  if (signal === "BUY") {
    const minConf = await getCurrentThreshold(mode);
    if (minConf > 0) {
      const pass = confidence >= minConf;
      gates.push({ name: "Confidence", status: pass ? "pass" : "block",
        detail: `${confidence.toFixed(2)} ${pass ? "≥" : "<"} learned threshold ${minConf.toFixed(2)}` });
    } else {
      gates.push({ name: "Confidence", status: "n/a", detail: "no learned threshold yet" });
    }
    if (pwinExists) {
      const minPwin = await getMinPwinThreshold(mode);
      if (minPwin > 0) {
        const pass = pwin >= minPwin;
        gates.push({ name: "p(win)", status: pass ? "pass" : "block",
          detail: `${pwin.toFixed(2)} ${pass ? "≥" : "<"} threshold ${minPwin.toFixed(2)}` });
      } else {
        gates.push({ name: "p(win)", status: "n/a", detail: `p(win) ${pwin.toFixed(2)} — gate disabled` });
      }
    } else {
      gates.push({ name: "p(win)", status: "n/a", detail: "model not trained yet (need ≥30 closed trades)" });
    }
    const allowed = await rotationAllowsEntry(mode, symbol);
    gates.push({ name: "Asset rotation", status: allowed ? "pass" : "block",
      detail: allowed ? `${symbol} is in the active rotation set` : `${symbol} is not in the active rotation set` });
    const HOLD_LOCK_MS = 5 * 60 * 1000;
    const existing = heldNow;
    if (existing[0]) {
      const heldForMs = Date.now() - new Date(existing[0].openedAt).getTime();
      const heldMin = Math.floor(heldForMs / 60000);
      if (heldForMs >= HOLD_LOCK_MS) {
        gates.push({ name: "Hold lock", status: "block",
          detail: `position open ${heldMin}m ≥ 5m — no add-ons until TP/SL closes it` });
      } else {
        gates.push({ name: "Hold lock", status: "pass",
          detail: `position open ${heldMin}m < 5m — add-ons still allowed` });
      }
    } else {
      gates.push({ name: "Hold lock", status: "n/a", detail: "no open position" });
    }
  } else {
    for (const name of ["Confidence", "p(win)", "Asset rotation", "Hold lock"]) {
      gates.push({ name, status: "n/a", detail: `signal is ${signal} — entry gates do not apply` });
    }
  }
  gates.push(riskMonitorGate);

  let tpPct: number | null = config?.takeProfitPercent ?? null;
  let slPct: number | null = config?.stopLossPercent ?? null;
  let tpSlSource = "agent default";
  if (config?.adaptiveTpSl) {
    const learned = await getOptimalTpSl(modelMeta?.tradeGrade ?? null, regime);
    tpPct = learned.tp; slPct = learned.sl;
    tpSlSource = `adaptive ${learned.source} (${learned.samples} samples, ${regime})`;
  }
  if (modelMeta?.takeProfitPct !== null && modelMeta?.takeProfitPct !== undefined) {
    tpPct = modelMeta.takeProfitPct; tpSlSource = "MIA brain";
  }
  if (modelMeta?.stopLossPct !== null && modelMeta?.stopLossPct !== undefined) {
    slPct = modelMeta.stopLossPct; tpSlSource = "MIA brain";
  }

  const blocked = signal === "BUY" && gates.some((g) => g.status === "block" && g.name !== "Risk monitor");
  const finalAction: "BUY" | "SELL" | "HOLD" = blocked ? "HOLD" : signal;

  return {
    symbol,
    mode,
    price,
    signal,
    confidence,
    reasoning,
    regime,
    predictedNextRegime: nextR.predicted,
    predictedNextRegimeProb: nextR.prob,
    strategy,
    entryQuality,
    tradeGrade,
    positionSize,
    pwin,
    pwinModelExists: pwinExists,
    takeProfitPct: tpPct,
    stopLossPct: slPct,
    tpSlSource,
    gates,
    finalAction,
    timestamp: new Date().toISOString(),
  };
}

// GET /api/trading/inspect-signal — preview the next decision MIA would make
// for a symbol without writing anything to the database. Mirrors the signal
// pipeline used by /run and /run-all so users can audit gates and reasoning.
router.get("/inspect-signal", async (req, res) => {
  const { symbol, mode: modeRaw } = req.query as { symbol?: string; mode?: string };
  if (!symbol) return res.status(400).json({ error: "symbol is required" });
  const mode: "live" | "paper" = modeRaw === "paper" ? "paper" : "live";
  const result = await inspectSignal(symbol, mode);
  return res.json(result);
});

// POST /api/trading/inspect-signal-batch — run /inspect-signal for many symbols
// in a single round-trip. Per-symbol failures are returned as { symbol, error }
// entries instead of failing the whole batch, so the dashboard can render
// partial results when one symbol's pipeline blows up.
router.post("/inspect-signal-batch", async (req, res) => {
  const { symbols, mode: modeRaw } = (req.body ?? {}) as {
    symbols?: unknown;
    mode?: string;
  };
  if (!Array.isArray(symbols) || symbols.length === 0) {
    return res.status(400).json({ error: "symbols (non-empty array) is required" });
  }
  const cleaned = symbols
    .filter((s): s is string => typeof s === "string" && s.length > 0)
    .slice(0, 50);
  if (cleaned.length === 0) {
    return res.status(400).json({ error: "symbols must contain at least one non-empty string" });
  }
  const mode: "live" | "paper" = modeRaw === "paper" ? "paper" : "live";

  const settled = await Promise.allSettled(
    cleaned.map((sym) => inspectSignal(sym, mode)),
  );
  const results = settled.map((r, i) => {
    if (r.status === "fulfilled") {
      return { symbol: cleaned[i], inspection: r.value, error: null };
    }
    const message = r.reason instanceof Error ? r.reason.message : String(r.reason);
    logger.warn({ err: r.reason, symbol: cleaned[i] }, "inspect-signal-batch failed for symbol");
    return { symbol: cleaned[i], inspection: null, error: message };
  });
  return res.json({
    mode,
    requested: cleaned.length,
    results,
    timestamp: new Date().toISOString(),
  });
});

// POST /api/trading/run
router.post("/run", async (req, res) => {
  const { symbol, quantity: reqQty } = req.body as { symbol: string; quantity?: number };
  if (!symbol) return res.status(400).json({ error: "symbol is required" });

  const configs = await db.select().from(agentConfigTable).limit(1);
  const config = configs[0];
  const externalModelUrl = config?.externalModelUrl;

  const indicators = getLatestIndicators(symbol);
  const price = getCurrentPrice(symbol);
  const regime = detectRegime(indicators, price);

  let strategy: string;
  let autoNote: string | null;
  if ((config?.strategy ?? "momentum") === "auto") {
    const picked = await pickStrategyForContext(symbol, regime, "live");
    strategy = picked.strategy; autoNote = picked.rationale;
  } else {
    const r = await resolveStrategy(config?.strategy ?? undefined, "live");
    strategy = r.strategy; autoNote = r.autoNote;
  }

  let signal: "BUY" | "SELL" | "HOLD";
  let confidence: number;
  let reasoning: string[];
  let modelMeta: ModelMeta | null = null;

  if (externalModelUrl) {
    const brainConfig = buildBrainConfig(config ?? null, "live");
    const result = await callExternalModel(externalModelUrl, symbol, price, indicators, brainConfig);
    if (result) {
      ({ signal, confidence, reasoning } = result);
      modelMeta = { entryQuality: result.entryQuality, tradeGrade: result.tradeGrade, positionSize: result.positionSize, takeProfitPct: result.takeProfitPct, stopLossPct: result.stopLossPct };
      reasoning = [`[External Model] ${reasoning[0]}`, ...reasoning.slice(1)];
    } else {
      const fallback = generateTradingSignal(symbol, strategy, indicators, price);
      signal = fallback.signal; confidence = fallback.confidence;
      reasoning = ["[External Model unavailable — using built-in fallback]", ...fallback.reasoning];
    }
  } else {
    ({ signal, confidence, reasoning } = generateTradingSignal(symbol, strategy, indicators, price));
  }
  const graded = applyMiaGrade(signal, reasoning, modelMeta, confidence, config?.minConfidenceToBuyLive ?? 0);
  signal = graded.signal; reasoning = graded.reasoning;
  const risk = await resolveRiskTolerance(config?.riskTolerance, "live");
  if (risk.note) reasoning = [risk.note, ...reasoning];
  const sizeMult = graded.sizeMult * risk.sizeMult;
  const adj = await applyMemoryToSignal({ signal, confidence, reasoning }, strategy, symbol, regime, "live");
  signal = adj.signal; confidence = adj.confidence;
  reasoning = [`[regime: ${regime}]`, ...adj.reasoning];
  if (autoNote) reasoning = [autoNote, ...reasoning];

  const { getSelectedSymbolsFor } = await import("./market.js");
  const selectedAll = await getSelectedSymbolsFor("live");
  // Equal-weight divisor uses *eligible* (rotation-allowed) count so cooldowns
  // don't strand capital — survivors get the full per-slot budget.
  const numSymbols = await countEligible("live", selectedAll);
  const perSymbolBudget = await getPerSymbolBudget("live", numSymbols);
  const maxPos = config?.maxPositionSize || 10000;
  const tradeBudget = await computeTradeBudget("live", config);
  const cappedBudget = tradeBudget !== null
    ? Math.min(tradeBudget, perSymbolBudget)
    : perSymbolBudget;
  const baseAutoQty = cappedBudget > 0
    ? Math.round((cappedBudget / price) * 1e6) / 1e6
    : Math.round(((maxPos * confidence) / price) * 1e6) / 1e6;
  // MIA returns positionSize in 0-1 — scale the per-symbol budget down to
  // honor its quality-based sizing recommendation (e.g. 0.32 → use 32%).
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
      .where(and(eq(positionsTable.symbol, symbol), eq(positionsTable.mode, "live")));
    if (positions[0]) {
      pnl = Math.round((price - positions[0].avgCost) * positions[0].quantity * 100) / 100;
      closedPos = { avgCost: positions[0].avgCost, quantity: positions[0].quantity, openedAt: positions[0].openedAt, entrySnapshot: positions[0].entrySnapshot ?? null, entryStrategy: positions[0].entryStrategy ?? null, regimeAtEntry: positions[0].regimeAtEntry ?? null };
      const _p = positions[0];
      await db.delete(positionsTable)
        .where(and(eq(positionsTable.symbol, symbol), eq(positionsTable.mode, "live")));
      try {
        await recordTradeOutcome({
          symbol, mode: "live",
          entryPrice: _p.avgCost, exitPrice: price, quantity: _p.quantity,
          openedAt: _p.openedAt,
          mfePrice: _p.mfePrice ?? Math.max(_p.avgCost, price),
          maePrice: _p.maePrice ?? Math.min(_p.avgCost, price),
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
    const minConf = await getCurrentThreshold("live");
    if (minConf > 0 && confidence < minConf) {
      effectiveSignal = "HOLD";
      reasoning = [`[Confidence gate: ${confidence.toFixed(2)} < learned threshold ${minConf.toFixed(2)} — entry blocked]`, ...reasoning];
    } else {
      await refreshRotation("live", selectedAll);
      const allowed = await rotationAllowsEntry("live", symbol);
      if (!allowed) {
        effectiveSignal = "HOLD";
        reasoning = [`[Asset rotation: ${symbol} not in active rotation set — entry blocked]`, ...reasoning];
      } else {
        const minPwin = await getMinPwinThreshold("live");
        if (minPwin > 0) {
          const stats = await getRecentSymbolStats("live", symbol);
          const nextR = await predictNextRegime("live", regime);
          const { pwin, modelExists } = await predictPwin("live", {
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
    scheduleThresholdRecompute("live");
    schedulePwinRetrain("live");
  }
  if (effectiveSignal === "BUY") {
    const HOLD_LOCK_MS = 5 * 60 * 1000;
    const existing = await db.select().from(positionsTable)
      .where(and(eq(positionsTable.symbol, symbol), eq(positionsTable.mode, "live")));
    const heldForMs = existing[0] ? Date.now() - new Date(existing[0].openedAt).getTime() : 0;
    const headroomUsd = await getSymbolBuyHeadroomUsd("live", symbol, numSymbols);
    if (existing[0] && heldForMs >= HOLD_LOCK_MS) {
      effectiveSignal = "HOLD";
      reasoning = [`[Holding ${symbol} for ${Math.floor(heldForMs / 60000)}m — locked: no more BUYs until TP/SL closes the position]`, ...reasoning];
    } else if (headroomUsd <= 0.01) {
      effectiveSignal = "HOLD";
      reasoning = [`[Equal-weight cap reached for ${symbol}: position already at its 1/${numSymbols} share of book]`, ...reasoning];
    } else {
      const headroomQty = Math.floor((headroomUsd / price) * 1e6) / 1e6;
      const cappedQty = Math.min(quantity, headroomQty);
      quantity = cappedQty;
      if (existing[0]) {
        const totalQty = existing[0].quantity + cappedQty;
        const avgCost = (existing[0].quantity * existing[0].avgCost + cappedQty * price) / totalQty;
        await db.update(positionsTable).set({ quantity: totalQty, avgCost })
          .where(and(eq(positionsTable.symbol, symbol), eq(positionsTable.mode, "live")));
      } else {
        let tpOv: number | null = null;
        let slOv: number | null = null;
        // Brain-provided tp/sl take priority. Only fall back to adaptive learn or
        // agent-config defaults if the brain didn't supply them (legacy/v1 brains).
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
          symbol, quantity: cappedQty, avgCost: price, mode: "live",
          tpPercentOverride: tpOv,
          slPercentOverride: slOv,
          mfePrice: price, maePrice: price, regimeAtEntry: regime,
          tradeGrade: modelMeta?.tradeGrade ?? null,
          entrySnapshot: makeEntrySnapshot(indicators),
          entryStrategy: strategy,
        });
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
    reasoning: reasoning.join(" | "),
    mode: "live",
  }).returning();

  if (effectiveSignal === "SELL" && pnl !== null && pnl > 0) {
    await db.insert(securedEarningsTable).values({
      mode: "live", amount: pnl, symbol, source: "agent-sell", tradeId: trade.id,
    });
  }
  if (effectiveSignal === "SELL" && closedPos && pnl !== null) {
    const holdSeconds = Math.max(0, Math.floor((Date.now() - new Date(closedPos.openedAt).getTime()) / 1000));
    try {
      await recordOutcome({
        symbol, strategy: closedPos.entryStrategy ?? strategy, mode: "live",
        entryPrice: closedPos.avgCost, exitPrice: price, quantity: closedPos.quantity,
        pnl, regime: coerceRegime(closedPos.regimeAtEntry ?? regime),
        indicators: snapshotToIndicators(closedPos.entrySnapshot, indicators), holdSeconds,
      });
    } catch {}
  }

  const tradeId = `TRD-${String(trade.id).padStart(6, "0")}`;

  return res.json({
    tradeId,
    symbol: trade.symbol,
    action: trade.action,
    quantity: trade.quantity,
    price: trade.price,
    confidence: trade.confidence,
    reasoning,
    timestamp: trade.timestamp.toISOString(),
    pnl: trade.pnl ?? null,
  });
});

// POST /api/trading/stop  (graceful agent shutdown — closes all open live positions)
router.post("/stop", async (_req, res) => {
  const result = startGracefulShutdown("live");
  return res.json({ ...result, state: getShutdownState("live") });
});

// GET /api/trading/stop/status
router.get("/stop/status", async (_req, res) => {
  return res.json(getShutdownState("live"));
});

// POST /api/trading/run-all  (run live agent on all selected symbols)
router.post("/run-all", async (req, res) => {
  const configs = await db.select().from(agentConfigTable).limit(1);
  const config = configs[0];
  const { strategy: globalFallbackStrategy, autoNote: globalAutoNote } = await resolveStrategy(config?.strategy ?? undefined, "live");
  const useContextStrategy = (config?.strategy ?? "momentum") === "auto";
  const externalModelUrl = config?.externalModelUrl;
  const maxPos = config?.maxPositionSize || 10000;
  const { getSelectedSymbolsFor: _gss } = await import("./market.js");
  const selected = await _gss("live");
  const cap = Math.max(1, Math.min(6, config?.maxConcurrentTrades ?? 6));
  const initialPool = selected.length > 0 ? selected : ["AAPL", "TSLA", "NVDA", "MSFT", "SPY"];
  // Auto-swap: if rotation has flagged any selected symbol as disabled, replace
  // it with the best-scored candidate from the broader universe (paper + live
  // both use this same path symmetrically).
  let activePool = initialPool;
  try {
    const universe = (await import("../lib/trading-engine.js")).getAllSymbols().map((s) => s.symbol);
    const swap = await autoSwapWatchlist("live", initialPool, universe, 6);
    if (swap.updated) activePool = swap.newSelection;
  } catch (e) {
    logger.warn({ err: e }, "auto-swap (live) failed");
  }
  const symbols = activePool.slice(0, cap);
  const takeProfitPct = config?.takeProfitPercent ?? null;
  const stopLossPct = config?.stopLossPercent ?? null;
  // Refresh rotation snapshot once for the whole sweep so multi-symbol BUY gating uses fresh data.
  await refreshRotation("live", activePool);

  const trades = [];

  // Risk-management sweep: check TP/SL on EVERY open live position, regardless of selection / cap
  const allHeld = await db.select().from(positionsTable).where(eq(positionsTable.mode, "live"));
  const tpSlClosed = new Set<string>();
  for (const pos of allHeld) {
    if (pos.avgCost <= 0) continue;
    const price = getCurrentPrice(pos.symbol);
    const pnlPct = ((price - pos.avgCost) / pos.avgCost) * 100;

    const newMfe = Math.max(pos.mfePrice ?? pos.avgCost, price);
    const newMae = Math.min(pos.maePrice ?? pos.avgCost, price);
    if (newMfe !== pos.mfePrice || newMae !== pos.maePrice) {
      try {
        await db.update(positionsTable)
          .set({ mfePrice: newMfe, maePrice: newMae })
          .where(and(eq(positionsTable.symbol, pos.symbol), eq(positionsTable.mode, "live")));
        pos.mfePrice = newMfe; pos.maePrice = newMae;
      } catch {}
    }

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
      .where(and(eq(positionsTable.symbol, pos.symbol), eq(positionsTable.mode, "live")));

    const sweepInd = getLatestIndicators(pos.symbol);
    const sweepRegime = detectRegime(sweepInd, price);
    const [trade] = await db.insert(tradesTable).values({
      symbol: pos.symbol,
      action: "SELL",
      quantity: pos.quantity,
      price,
      confidence: 1,
      pnl,
      strategy: globalFallbackStrategy,
      reasoning: triggerReason,
      mode: "live",
    }).returning();

    if (pnl > 0) {
      await db.insert(securedEarningsTable).values({
        mode: "live", amount: pnl, symbol: pos.symbol,
        source: triggerReason.startsWith("Take-profit") ? "take-profit" : "stop-loss",
        tradeId: trade.id,
      });
    }
    try {
      const holdSecondsTpSl = Math.max(0, Math.floor((Date.now() - new Date(pos.openedAt).getTime()) / 1000));
      await recordOutcome({
        symbol: pos.symbol, strategy: pos.entryStrategy ?? globalFallbackStrategy, mode: "live",
        entryPrice: pos.avgCost, exitPrice: price, quantity: pos.quantity,
        pnl, regime: coerceRegime(pos.regimeAtEntry ?? sweepRegime),
        indicators: snapshotToIndicators(pos.entrySnapshot ?? null, sweepInd), holdSeconds: holdSecondsTpSl,
      });
    } catch {}
    try {
      await recordTradeOutcome({
        symbol: pos.symbol, mode: "live",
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
      tradeId: `TRD-${String(trade.id).padStart(6, "0")}`,
      symbol: trade.symbol,
      action: trade.action,
      quantity: trade.quantity,
      price: trade.price,
      confidence: trade.confidence,
      reasoning: [triggerReason],
      timestamp: trade.timestamp.toISOString(),
      pnl: trade.pnl ?? null,
    });
  }

  const risk = await resolveRiskTolerance(config?.riskTolerance, "live");

  for (const symbol of symbols) {
    if (tpSlClosed.has(symbol)) continue;
    const indicators = getLatestIndicators(symbol);
    const price = getCurrentPrice(symbol);
    const regime = detectRegime(indicators, price);

    let strategy: string;
    let perSymbolNote: string | null = null;
    if (useContextStrategy) {
      const picked = await pickStrategyForContext(symbol, regime, "live");
      strategy = picked.strategy; perSymbolNote = picked.rationale;
    } else {
      strategy = globalFallbackStrategy;
    }

    let signal: "BUY" | "SELL" | "HOLD"; let confidence: number; let reasoning: string[];
    let modelMeta: ModelMeta | null = null;

    if (externalModelUrl) {
      const brainConfig = buildBrainConfig(config ?? null, "live");
      const result = await callExternalModel(externalModelUrl, symbol, price, indicators, brainConfig);
      if (result) {
        ({ signal, confidence, reasoning } = result);
        modelMeta = { entryQuality: result.entryQuality, tradeGrade: result.tradeGrade, positionSize: result.positionSize, takeProfitPct: result.takeProfitPct, stopLossPct: result.stopLossPct };
        reasoning = [`[External Model] ${reasoning[0]}`, ...reasoning.slice(1)];
      } else {
        const fb = generateTradingSignal(symbol, strategy, indicators, price);
        signal = fb.signal; confidence = fb.confidence;
        reasoning = ["[External Model unavailable — using built-in fallback]", ...fb.reasoning];
      }
    } else {
      ({ signal, confidence, reasoning } = generateTradingSignal(symbol, strategy, indicators, price));
    }
    const graded = applyMiaGrade(signal, reasoning, modelMeta, confidence, config?.minConfidenceToBuyLive ?? 0);
    signal = graded.signal; reasoning = graded.reasoning;
    if (risk.note) reasoning = [risk.note, ...reasoning];
    const sizeMult = graded.sizeMult * risk.sizeMult;
    const adj = await applyMemoryToSignal({ signal, confidence, reasoning }, strategy, symbol, regime, "live");
    signal = adj.signal; confidence = adj.confidence;
    reasoning = [`[regime: ${regime}]`, ...adj.reasoning];
    if (perSymbolNote) reasoning = [perSymbolNote, ...reasoning];
    else if (globalAutoNote) reasoning = [globalAutoNote, ...reasoning];

    const baseBudget = await computeTradeBudget("live", config);
    // Even-split divisor uses *eligible* (rotation-allowed) count so cooldowns
    // don't strand capital. If 6 selected but only 3 eligible, each of the 3
    // gets 1/3 of the budget rather than 1/6.
    const evenSplit = await countEligible("live", symbols);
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
        .where(and(eq(positionsTable.symbol, symbol), eq(positionsTable.mode, "live")));
      if (positions[0]) {
        pnl = Math.round((price - positions[0].avgCost) * positions[0].quantity * 100) / 100;
        closedPos = { avgCost: positions[0].avgCost, quantity: positions[0].quantity, openedAt: positions[0].openedAt, entrySnapshot: positions[0].entrySnapshot ?? null, entryStrategy: positions[0].entryStrategy ?? null, regimeAtEntry: positions[0].regimeAtEntry ?? null };
        const _p = positions[0];
        await db.delete(positionsTable)
          .where(and(eq(positionsTable.symbol, symbol), eq(positionsTable.mode, "live")));
        try {
          await recordTradeOutcome({
            symbol, mode: "live",
            entryPrice: _p.avgCost, exitPrice: price, quantity: _p.quantity,
            openedAt: _p.openedAt,
            mfePrice: _p.mfePrice ?? Math.max(_p.avgCost, price),
            maePrice: _p.maePrice ?? Math.min(_p.avgCost, price),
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
      const minConf = await getCurrentThreshold("live");
      if (minConf > 0 && confidence < minConf) {
        effectiveSignal = "HOLD";
        reasoning = [`[Confidence gate: ${confidence.toFixed(2)} < learned threshold ${minConf.toFixed(2)} — entry blocked]`, ...reasoning];
      } else {
        const allowed = await rotationAllowsEntry("live", symbol);
        if (!allowed) {
          effectiveSignal = "HOLD";
          reasoning = [`[Asset rotation: ${symbol} not in active rotation set — entry blocked]`, ...reasoning];
        } else {
          const minPwin = await getMinPwinThreshold("live");
          if (minPwin > 0) {
            const stats = await getRecentSymbolStats("live", symbol);
            const nextR = await predictNextRegime("live", regime);
            const { pwin, modelExists } = await predictPwin("live", {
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
      scheduleThresholdRecompute("live");
      schedulePwinRetrain("live");
    }
    if (effectiveSignal === "BUY") {
      const HOLD_LOCK_MS = 5 * 60 * 1000;
      const existing = await db.select().from(positionsTable)
        .where(and(eq(positionsTable.symbol, symbol), eq(positionsTable.mode, "live")));
      const heldForMs = existing[0] ? Date.now() - new Date(existing[0].openedAt).getTime() : 0;
      const headroomUsd = await getSymbolBuyHeadroomUsd("live", symbol, evenSplit);
      if (existing[0] && heldForMs >= HOLD_LOCK_MS) {
        effectiveSignal = "HOLD";
        reasoning = [`[Holding ${symbol} for ${Math.floor(heldForMs / 60000)}m — locked: no more BUYs until TP/SL closes the position]`, ...reasoning];
      } else if (headroomUsd <= 0.01) {
        effectiveSignal = "HOLD";
        reasoning = [`[Equal-weight cap reached for ${symbol}: position already at its 1/${evenSplit} share of book]`, ...reasoning];
      } else {
        const headroomQty = Math.floor((headroomUsd / price) * 1e6) / 1e6;
        const cappedQty = Math.min(quantity, headroomQty);
        quantity = cappedQty;
        if (existing[0]) {
          const totalQty = existing[0].quantity + cappedQty;
          const avgCost = (existing[0].quantity * existing[0].avgCost + cappedQty * price) / totalQty;
          await db.update(positionsTable).set({ quantity: totalQty, avgCost })
            .where(and(eq(positionsTable.symbol, symbol), eq(positionsTable.mode, "live")));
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
            symbol, quantity: cappedQty, avgCost: price, mode: "live",
            tpPercentOverride: tpOv,
            slPercentOverride: slOv,
            mfePrice: price, maePrice: price, regimeAtEntry: regime,
            tradeGrade: modelMeta?.tradeGrade ?? null,
            entrySnapshot: makeEntrySnapshot(indicators),
            entryStrategy: strategy,
          });
        }
      }
    }

    const [trade] = await db.insert(tradesTable).values({
      symbol, action: effectiveSignal,
      quantity: effectiveSignal === "HOLD" ? 0 : quantity,
      price, confidence, pnl, strategy,
      reasoning: reasoning.join(" | "),
      mode: "live",
    }).returning();

    if (effectiveSignal === "SELL" && pnl !== null && pnl > 0) {
      await db.insert(securedEarningsTable).values({
        mode: "live", amount: pnl, symbol, source: "agent-sell", tradeId: trade.id,
      });
    }
    if (effectiveSignal === "SELL" && closedPos && pnl !== null) {
      const holdSeconds = Math.max(0, Math.floor((Date.now() - new Date(closedPos.openedAt).getTime()) / 1000));
      try {
        await recordOutcome({
          symbol, strategy: closedPos.entryStrategy ?? strategy, mode: "live",
          entryPrice: closedPos.avgCost, exitPrice: price, quantity: closedPos.quantity,
          pnl, regime: coerceRegime(closedPos.regimeAtEntry ?? regime),
          indicators: snapshotToIndicators(closedPos.entrySnapshot, indicators), holdSeconds,
        });
      } catch {}
    }

    trades.push({
      tradeId: `TRD-${String(trade.id).padStart(6, "0")}`,
      symbol: trade.symbol, action: trade.action,
      quantity: trade.quantity, price: trade.price,
      confidence: trade.confidence, reasoning,
      timestamp: trade.timestamp.toISOString(),
      pnl: trade.pnl ?? null,
    });
  }

  return res.json({ symbols, trades, executed: trades.filter(t => t.action !== "HOLD").length });
});

// GET /api/trading/config
router.get("/config", async (req, res) => {
  const configs = await db.select().from(agentConfigTable).limit(1);
  if (configs.length === 0) {
    const [config] = await db.insert(agentConfigTable).values({}).returning();
    return res.json({
      strategy: config.strategy,
      riskTolerance: config.riskTolerance,
      maxPositionSize: config.maxPositionSize,
      stopLossPercent: config.stopLossPercent,
      takeProfitPercent: config.takeProfitPercent,
      rebalanceInterval: config.rebalanceInterval,
      executionTiming: config.executionTiming,
      enabled: config.enabled,
      externalModelUrl: config.externalModelUrl ?? null,
      coinbaseApiKey: null,
      coinbaseApiSecret: null,
      coinbaseConnected: false,
      maxConcurrentTrades: config.maxConcurrentTrades,
      tradeSizeUsd: config.tradeSizeUsd ?? null,
      tradeSizePercent: config.tradeSizePercent ?? null,
      adaptiveTpSl: !!config.adaptiveTpSl,
      learningEnabled: config.learningEnabled !== false,
      learningAggressiveness: config.learningAggressiveness ?? 0.5,
      minConfidenceToBuyLive: config.minConfidenceToBuyLive ?? 0,
      minConfidenceToBuyPaper: config.minConfidenceToBuyPaper ?? 0,
      autoConfigEnabled: !!config.autoConfigEnabled,
      autoConfigAggressiveness: config.autoConfigAggressiveness ?? 0.3,
      assetRotationEnabled: !!config.assetRotationEnabled,
    });
  }
  const c = configs[0];
  return res.json({
    strategy: c.strategy,
    riskTolerance: c.riskTolerance,
    maxPositionSize: c.maxPositionSize,
    stopLossPercent: c.stopLossPercent,
    takeProfitPercent: c.takeProfitPercent,
    rebalanceInterval: c.rebalanceInterval,
    executionTiming: c.executionTiming,
    enabled: c.enabled,
    tradeSizeUsd: c.tradeSizeUsd ?? null,
    externalModelUrl: c.externalModelUrl ?? null,
    coinbaseApiKey: c.coinbaseApiKey ? `${c.coinbaseApiKey.slice(0, 8)}${"•".repeat(Math.max(0, c.coinbaseApiKey.length - 8))}` : null,
    coinbaseApiSecret: c.coinbaseApiSecret ? "•".repeat(24) : null,
    coinbaseConnected: !!(c.coinbaseApiKey && c.coinbaseApiSecret),
    maxConcurrentTrades: c.maxConcurrentTrades,
    tradeSizePercent: c.tradeSizePercent ?? null,
    adaptiveTpSl: !!c.adaptiveTpSl,
    assetRotationEnabled: !!c.assetRotationEnabled,
    assetRotationAutoSwap: c.assetRotationAutoSwap !== false,
    assetRotationMaxActive: c.assetRotationMaxActive,
    assetRotationCoreSlots: c.assetRotationCoreSlots,
    assetRotationIntervalSec: c.assetRotationIntervalSec,
    assetRotationDisableCooldownSec: c.assetRotationDisableCooldownSec,
    assetRotationLossStreak: c.assetRotationLossStreak,
    assetRotationDrawdownPct: c.assetRotationDrawdownPct,
    assetRotationStickyBonus: c.assetRotationStickyBonus,
    assetRotationLookbackTrades: c.assetRotationLookbackTrades,
    learningEnabled: c.learningEnabled !== false,
    learningAggressiveness: c.learningAggressiveness ?? 0.5,
    minConfidenceToBuyLive: c.minConfidenceToBuyLive ?? 0,
    minConfidenceToBuyPaper: c.minConfidenceToBuyPaper ?? 0,
    autoConfigEnabled: !!c.autoConfigEnabled,
    autoConfigAggressiveness: c.autoConfigAggressiveness ?? 0.3,
  });
});

// PUT /api/trading/config
router.put("/config", async (req, res) => {
  const configs = await db.select().from(agentConfigTable).limit(1);
  const updates: Partial<typeof req.body> = {};
  const allowed = ["strategy", "riskTolerance", "maxPositionSize", "stopLossPercent", "takeProfitPercent", "rebalanceInterval", "executionTiming", "enabled", "externalModelUrl", "coinbaseApiKey", "coinbaseApiSecret", "maxConcurrentTrades", "tradeSizeUsd", "tradeSizePercent", "adaptiveTpSl", "assetRotationEnabled", "assetRotationAutoSwap", "assetRotationMaxActive", "assetRotationCoreSlots", "assetRotationIntervalSec", "assetRotationDisableCooldownSec", "assetRotationLossStreak", "assetRotationDrawdownPct", "assetRotationStickyBonus", "assetRotationLookbackTrades", "learningEnabled", "learningAggressiveness", "minConfidenceToBuyLive", "minConfidenceToBuyPaper", "autoConfigEnabled", "autoConfigAggressiveness"];
  for (const key of allowed) {
    if (req.body[key] !== undefined) updates[key] = req.body[key];
  }

  if (configs.length === 0) {
    const [c] = await db.insert(agentConfigTable).values({ ...updates }).returning();
    return res.json({
      ...c,
      externalModelUrl: c.externalModelUrl ?? null,
      minConfidenceToBuyLive: c.minConfidenceToBuyLive ?? 0,
      minConfidenceToBuyPaper: c.minConfidenceToBuyPaper ?? 0,
    });
  }

  const dbUpdates: Record<string, unknown> = {};
  if (updates.strategy) dbUpdates.strategy = updates.strategy;
  if (updates.riskTolerance) dbUpdates.riskTolerance = updates.riskTolerance;
  if (updates.maxPositionSize !== undefined) dbUpdates.maxPositionSize = updates.maxPositionSize;
  if (updates.stopLossPercent !== undefined) dbUpdates.stopLossPercent = updates.stopLossPercent;
  if (updates.takeProfitPercent !== undefined) dbUpdates.takeProfitPercent = updates.takeProfitPercent;
  if (updates.rebalanceInterval) dbUpdates.rebalanceInterval = updates.rebalanceInterval;
  if (updates.enabled !== undefined) dbUpdates.enabled = updates.enabled;
  if ("externalModelUrl" in updates) dbUpdates.externalModelUrl = updates.externalModelUrl || null;
  if ("coinbaseApiKey" in updates) dbUpdates.coinbaseApiKey = updates.coinbaseApiKey || null;
  if ("coinbaseApiSecret" in updates) dbUpdates.coinbaseApiSecret = updates.coinbaseApiSecret || null;
  if (updates.maxConcurrentTrades !== undefined) {
    const n = Number(updates.maxConcurrentTrades);
    if (Number.isFinite(n)) dbUpdates.maxConcurrentTrades = Math.max(1, Math.min(6, Math.floor(n)));
  }
  if ("tradeSizeUsd" in updates) {
    if (updates.tradeSizeUsd === null || updates.tradeSizeUsd === "" || updates.tradeSizeUsd === undefined) {
      dbUpdates.tradeSizeUsd = null;
    } else {
      const n = Number(updates.tradeSizeUsd);
      dbUpdates.tradeSizeUsd = Number.isFinite(n) && n > 0 ? n : null;
    }
  }
  if ("tradeSizePercent" in updates) {
    if (updates.tradeSizePercent === null || updates.tradeSizePercent === "" || updates.tradeSizePercent === undefined) {
      dbUpdates.tradeSizePercent = null;
    } else {
      const n = Number(updates.tradeSizePercent);
      dbUpdates.tradeSizePercent = Number.isFinite(n) && n > 0 ? Math.min(100, n) : null;
    }
  }
  if (updates.adaptiveTpSl !== undefined) dbUpdates.adaptiveTpSl = !!updates.adaptiveTpSl;
  if (updates.autoConfigEnabled !== undefined) dbUpdates.autoConfigEnabled = !!updates.autoConfigEnabled;
  if (updates.autoConfigAggressiveness !== undefined) {
    const n = Number(updates.autoConfigAggressiveness);
    if (Number.isFinite(n)) dbUpdates.autoConfigAggressiveness = Math.max(0, Math.min(1, n));
  }
  if (updates.minConfidenceToBuyLive !== undefined) {
    const n = Number(updates.minConfidenceToBuyLive);
    if (Number.isFinite(n)) dbUpdates.minConfidenceToBuyLive = Math.max(0, Math.min(1, n));
  }
  if (updates.minConfidenceToBuyPaper !== undefined) {
    const n = Number(updates.minConfidenceToBuyPaper);
    if (Number.isFinite(n)) dbUpdates.minConfidenceToBuyPaper = Math.max(0, Math.min(1, n));
  }
  if (updates.assetRotationEnabled !== undefined) dbUpdates.assetRotationEnabled = !!updates.assetRotationEnabled;
  if (updates.assetRotationAutoSwap !== undefined) dbUpdates.assetRotationAutoSwap = !!updates.assetRotationAutoSwap;
  const intCols = ["assetRotationMaxActive", "assetRotationCoreSlots", "assetRotationIntervalSec", "assetRotationDisableCooldownSec", "assetRotationLossStreak", "assetRotationLookbackTrades"] as const;
  for (const k of intCols) {
    if (updates[k] !== undefined) {
      const n = Number(updates[k]);
      if (Number.isFinite(n)) dbUpdates[k] = Math.max(1, Math.floor(n));
    }
  }
  for (const k of ["assetRotationDrawdownPct", "assetRotationStickyBonus"] as const) {
    if (updates[k] !== undefined) {
      const n = Number(updates[k]);
      if (Number.isFinite(n)) dbUpdates[k] = n;
    }
  }
  if (updates.learningEnabled !== undefined) dbUpdates.learningEnabled = !!updates.learningEnabled;
  if (updates.learningAggressiveness !== undefined) {
    const n = Number(updates.learningAggressiveness);
    if (Number.isFinite(n)) dbUpdates.learningAggressiveness = Math.max(0, Math.min(1, n));
  }
  for (const k of ["minConfidenceToBuyLive", "minConfidenceToBuyPaper"] as const) {
    if (updates[k] !== undefined) {
      const n = Number(updates[k]);
      if (Number.isFinite(n)) dbUpdates[k] = Math.max(0, Math.min(1, n));
    }
  }
  dbUpdates.updatedAt = new Date();

  const [c] = await db.update(agentConfigTable).set(dbUpdates).where(eq(agentConfigTable.id, configs[0].id)).returning();
  invalidateLearningFlags();
  return res.json({
    strategy: c.strategy,
    riskTolerance: c.riskTolerance,
    maxPositionSize: c.maxPositionSize,
    stopLossPercent: c.stopLossPercent,
    takeProfitPercent: c.takeProfitPercent,
    rebalanceInterval: c.rebalanceInterval,
    enabled: c.enabled,
    externalModelUrl: c.externalModelUrl ?? null,
    coinbaseApiKey: c.coinbaseApiKey ? `${c.coinbaseApiKey.slice(0, 8)}${"•".repeat(Math.max(0, c.coinbaseApiKey.length - 8))}` : null,
    coinbaseApiSecret: c.coinbaseApiSecret ? "•".repeat(24) : null,
    coinbaseConnected: !!(c.coinbaseApiKey && c.coinbaseApiSecret),
    maxConcurrentTrades: c.maxConcurrentTrades,
    tradeSizeUsd: c.tradeSizeUsd ?? null,
    tradeSizePercent: c.tradeSizePercent ?? null,
    learningEnabled: c.learningEnabled !== false,
    learningAggressiveness: c.learningAggressiveness ?? 0.5,
    minConfidenceToBuyLive: c.minConfidenceToBuyLive ?? 0,
    minConfidenceToBuyPaper: c.minConfidenceToBuyPaper ?? 0,
  });
});

// GET /api/trading/history
router.get("/history", async (req, res) => {
  const { symbol, limit = "50", mode = "live" } = req.query as { symbol?: string; limit?: string; mode?: string };
  const lim = Math.min(parseInt(limit) || 50, 200);
  const modeFilter = mode === "all" ? null : (mode === "paper" ? "paper" : "live");

  const conditions = [];
  if (symbol) conditions.push(eq(tradesTable.symbol, symbol));
  if (modeFilter) conditions.push(eq(tradesTable.mode, modeFilter));
  const whereClause = conditions.length > 0 ? (conditions.length === 1 ? conditions[0] : and(...conditions)) : undefined;

  const query = db.select().from(tradesTable);
  const results = await (whereClause ? query.where(whereClause) : query)
    .orderBy(desc(tradesTable.timestamp)).limit(lim);

  return res.json(results.map(t => ({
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
    mode: t.mode,
  })));
});

export default router;
