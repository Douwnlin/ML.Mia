import { Router } from "express";
import { db } from "@workspace/db";
import {
  agentConfigTable,
  tradesTable,
  positionsTable,
  portfolioSnapshotsTable,
  securedEarningsTable,
} from "@workspace/db";
import { eq, desc, sql, and } from "drizzle-orm";
import { resolveStrategy } from "../lib/strategy-picker.js";
import { detectRegime, pickStrategyForContext, applyMemoryToSignal, recordOutcome } from "../lib/self-learning.js";
import { computeTradeBudget, getSymbolBuyHeadroomUsd, getPerSymbolBudget } from "../lib/trade-budget.js";
import { startGracefulShutdown, getShutdownState } from "../lib/graceful-shutdown.js";
import {
  generateCandles,
  getLatestIndicators,
  generateTradingSignal,
  getCurrentPrice,
  getAllSymbols,
} from "../lib/trading-engine.js";

const router = Router();

async function callExternalModel(
  url: string,
  symbol: string,
  price: number,
  indicators: ReturnType<typeof getLatestIndicators>
): Promise<{ signal: "BUY" | "SELL" | "HOLD"; confidence: number; reasoning: string[] } | null> {
  try {
    const response = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ symbol, price, indicators }),
      signal: AbortSignal.timeout(10000),
    });
    if (!response.ok) return null;
    const data = await response.json() as { signal?: string; confidence?: number; reasoning?: string | string[] };
    const signal = (["BUY", "SELL", "HOLD"].includes(data.signal ?? "") ? data.signal : "HOLD") as "BUY" | "SELL" | "HOLD";
    const confidence = typeof data.confidence === "number" ? Math.min(Math.max(data.confidence, 0), 1) : 0.5;
    const reasoning = Array.isArray(data.reasoning)
      ? data.reasoning
      : typeof data.reasoning === "string"
      ? [data.reasoning]
      : [`External model returned signal: ${signal}`];
    return { signal, confidence, reasoning };
  } catch {
    return null;
  }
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

  if (externalModelUrl) {
    const result = await callExternalModel(externalModelUrl, symbol, price, indicators);
    if (result) {
      ({ signal, confidence, reasoning } = result);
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
    price,
    reasoning,
    indicators,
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

  if (externalModelUrl) {
    const result = await callExternalModel(externalModelUrl, symbol, price, indicators);
    if (result) {
      ({ signal, confidence, reasoning } = result);
      reasoning = [`[External Model] ${reasoning[0]}`, ...reasoning.slice(1)];
    } else {
      const fallback = generateTradingSignal(symbol, strategy, indicators, price);
      signal = fallback.signal; confidence = fallback.confidence;
      reasoning = ["[External Model unavailable — using built-in fallback]", ...fallback.reasoning];
    }
  } else {
    ({ signal, confidence, reasoning } = generateTradingSignal(symbol, strategy, indicators, price));
  }
  const adj = await applyMemoryToSignal({ signal, confidence, reasoning }, strategy, symbol, regime, "live");
  signal = adj.signal; confidence = adj.confidence;
  reasoning = [`[regime: ${regime}]`, ...adj.reasoning];
  if (autoNote) reasoning = [autoNote, ...reasoning];
  if (signal === "SELL") {
    reasoning = ["[SELL suppressed — agent only exits via stop-loss]", ...reasoning];
    signal = "HOLD";
  }

  const { getSelectedSymbolsFor } = await import("./market.js");
  const selectedAll = await getSelectedSymbolsFor("live");
  const numSymbols = selectedAll.length || 1;
  const perSymbolBudget = await getPerSymbolBudget("live", numSymbols);
  const maxPos = config?.maxPositionSize || 10000;
  const tradeBudget = await computeTradeBudget("live", config);
  const cappedBudget = tradeBudget !== null
    ? Math.min(tradeBudget, perSymbolBudget)
    : perSymbolBudget;
  const autoQty = cappedBudget > 0
    ? Math.round((cappedBudget / price) * 1e6) / 1e6
    : Math.round(((maxPos * confidence) / price) * 1e6) / 1e6;
  let quantity = reqQty ?? Math.max(0.000001, autoQty);

  let pnl: number | null = null;
  let effectiveSignal: "BUY" | "SELL" | "HOLD" = signal;
  let closedPos: { avgCost: number; quantity: number; openedAt: Date } | null = null;
  if (signal === "SELL") {
    const positions = await db.select().from(positionsTable)
      .where(and(eq(positionsTable.symbol, symbol), eq(positionsTable.mode, "live")));
    if (positions[0]) {
      pnl = Math.round((price - positions[0].avgCost) * positions[0].quantity * 100) / 100;
      closedPos = { avgCost: positions[0].avgCost, quantity: positions[0].quantity, openedAt: positions[0].openedAt };
      await db.delete(positionsTable)
        .where(and(eq(positionsTable.symbol, symbol), eq(positionsTable.mode, "live")));
    } else {
      effectiveSignal = "HOLD";
      reasoning = [`No open ${symbol} position to sell — skipping`, ...reasoning];
    }
  } else if (signal === "BUY") {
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
        await db.insert(positionsTable).values({ symbol, quantity: cappedQty, avgCost: price, mode: "live" });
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
        symbol, strategy, mode: "live",
        entryPrice: closedPos.avgCost, exitPrice: price, quantity: closedPos.quantity,
        pnl, regime, indicators, holdSeconds,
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
  const cap = Math.max(1, Math.min(5, config?.maxConcurrentTrades ?? 5));
  const pool = selected.length > 0 ? selected : ["AAPL", "TSLA", "NVDA", "MSFT", "SPY"];
  const symbols = pool.slice(0, cap);
  const takeProfitPct = config?.takeProfitPercent ?? null;
  const stopLossPct = config?.stopLossPercent ?? null;

  const trades = [];

  // Risk-management sweep: check TP/SL on EVERY open live position, regardless of selection / cap
  const allHeld = await db.select().from(positionsTable).where(eq(positionsTable.mode, "live"));
  const tpSlClosed = new Set<string>();
  for (const pos of allHeld) {
    if (pos.avgCost <= 0) continue;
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
        symbol: pos.symbol, strategy: globalFallbackStrategy, mode: "live",
        entryPrice: pos.avgCost, exitPrice: price, quantity: pos.quantity,
        pnl, regime: sweepRegime, indicators: sweepInd, holdSeconds: holdSecondsTpSl,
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

    if (externalModelUrl) {
      const result = await callExternalModel(externalModelUrl, symbol, price, indicators);
      if (result) {
        ({ signal, confidence, reasoning } = result);
        reasoning = [`[External Model] ${reasoning[0]}`, ...reasoning.slice(1)];
      } else {
        const fb = generateTradingSignal(symbol, strategy, indicators, price);
        signal = fb.signal; confidence = fb.confidence;
        reasoning = ["[External Model unavailable — using built-in fallback]", ...fb.reasoning];
      }
    } else {
      ({ signal, confidence, reasoning } = generateTradingSignal(symbol, strategy, indicators, price));
    }
    const adj = await applyMemoryToSignal({ signal, confidence, reasoning }, strategy, symbol, regime, "live");
    signal = adj.signal; confidence = adj.confidence;
    reasoning = [`[regime: ${regime}]`, ...adj.reasoning];
    if (perSymbolNote) reasoning = [perSymbolNote, ...reasoning];
    else if (globalAutoNote) reasoning = [globalAutoNote, ...reasoning];
    if (signal === "SELL") {
      reasoning = ["[SELL suppressed — agent only exits via stop-loss]", ...reasoning];
      signal = "HOLD";
    }

    const baseBudget = await computeTradeBudget("live", config);
    const evenSplit = symbols.length > 0 ? symbols.length : 1;
    const tradeBudget = baseBudget !== null ? baseBudget / evenSplit : null;
    const autoQty = tradeBudget !== null
      ? Math.round((tradeBudget / price) * 1e6) / 1e6
      : Math.round(((maxPos * confidence) / evenSplit / price) * 1e6) / 1e6;
    if (tradeBudget !== null && symbols.length > 1) {
      reasoning = [`[Even split: budget ÷ ${symbols.length} symbols]`, ...reasoning];
    }
    let quantity = Math.max(0.000001, autoQty);
    let pnl: number | null = null;
    let effectiveSignal: "BUY" | "SELL" | "HOLD" = signal;
    let closedPos: { avgCost: number; quantity: number; openedAt: Date } | null = null;
    if (signal === "SELL") {
      const positions = await db.select().from(positionsTable)
        .where(and(eq(positionsTable.symbol, symbol), eq(positionsTable.mode, "live")));
      if (positions[0]) {
        pnl = Math.round((price - positions[0].avgCost) * positions[0].quantity * 100) / 100;
        closedPos = { avgCost: positions[0].avgCost, quantity: positions[0].quantity, openedAt: positions[0].openedAt };
        await db.delete(positionsTable)
          .where(and(eq(positionsTable.symbol, symbol), eq(positionsTable.mode, "live")));
      } else {
        effectiveSignal = "HOLD";
        reasoning = [`No open ${symbol} position to sell — skipping`, ...reasoning];
      }
    } else if (signal === "BUY") {
      const HOLD_LOCK_MS = 5 * 60 * 1000;
      const existing = await db.select().from(positionsTable)
        .where(and(eq(positionsTable.symbol, symbol), eq(positionsTable.mode, "live")));
      const heldForMs = existing[0] ? Date.now() - new Date(existing[0].openedAt).getTime() : 0;
      const headroomUsd = await getSymbolBuyHeadroomUsd("live", symbol, symbols.length || 1);
      if (existing[0] && heldForMs >= HOLD_LOCK_MS) {
        effectiveSignal = "HOLD";
        reasoning = [`[Holding ${symbol} for ${Math.floor(heldForMs / 60000)}m — locked: no more BUYs until TP/SL closes the position]`, ...reasoning];
      } else if (headroomUsd <= 0.01) {
        effectiveSignal = "HOLD";
        reasoning = [`[Equal-weight cap reached for ${symbol}: position already at its 1/${symbols.length} share of book]`, ...reasoning];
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
          await db.insert(positionsTable).values({ symbol, quantity: cappedQty, avgCost: price, mode: "live" });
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
          symbol, strategy, mode: "live",
          entryPrice: closedPos.avgCost, exitPrice: price, quantity: closedPos.quantity,
          pnl, regime, indicators, holdSeconds,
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
  });
});

// PUT /api/trading/config
router.put("/config", async (req, res) => {
  const configs = await db.select().from(agentConfigTable).limit(1);
  const updates: Partial<typeof req.body> = {};
  const allowed = ["strategy", "riskTolerance", "maxPositionSize", "stopLossPercent", "takeProfitPercent", "rebalanceInterval", "executionTiming", "enabled", "externalModelUrl", "coinbaseApiKey", "coinbaseApiSecret", "maxConcurrentTrades", "tradeSizeUsd", "tradeSizePercent"];
  for (const key of allowed) {
    if (req.body[key] !== undefined) updates[key] = req.body[key];
  }

  if (configs.length === 0) {
    const [c] = await db.insert(agentConfigTable).values({ ...updates }).returning();
    return res.json({ ...c, externalModelUrl: c.externalModelUrl ?? null });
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
    if (Number.isFinite(n)) dbUpdates.maxConcurrentTrades = Math.max(1, Math.min(5, Math.floor(n)));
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
  dbUpdates.updatedAt = new Date();

  const [c] = await db.update(agentConfigTable).set(dbUpdates).where(eq(agentConfigTable.id, configs[0].id)).returning();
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
