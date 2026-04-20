import { Router } from "express";
import { generateCandles, getLatestIndicators, generateTradingSignal, getCurrentPrice, getAllSymbols } from "../lib/trading-engine.js";
import { db } from "@workspace/db";
import { agentConfigTable, tradesTable } from "@workspace/db";
import { eq } from "drizzle-orm";

const router = Router();

const MAX_SELECTED = 5;
const DEFAULT_SELECTED = ["AAPL", "TSLA", "NVDA", "MSFT", "SPY"];

async function getSelectedSymbols(): Promise<string[]> {
  const configs = await db.select().from(agentConfigTable).limit(1);
  const cfg = configs[0];
  const sel = (cfg?.selectedSymbols as string[] | undefined) ?? [];
  return sel.length > 0 ? sel.slice(0, MAX_SELECTED) : DEFAULT_SELECTED;
}

function buildSymbolSnapshot(symbol: string, name: string, strategy: string) {
  const price = getCurrentPrice(symbol);
  const indicators = getLatestIndicators(symbol);
  const { signal } = generateTradingSignal(symbol, strategy, indicators, price);
  const candles = generateCandles(symbol, 2);
  const prevClose = candles.length > 1 ? candles[candles.length - 2].close : price;
  const change = Math.round((price - prevClose) * 100) / 100;
  const changePercent = Math.round(((price - prevClose) / prevClose) * 10000) / 100;
  return {
    symbol,
    name,
    currentPrice: price,
    change,
    changePercent,
    volume: candles[candles.length - 1].volume,
    signal,
  };
}

const PERIOD_DAYS: Record<string, number> = {
  "1d": 1,
  "5d": 5,
  "1mo": 30,
  "3mo": 90,
};

// GET /api/market/price-history
router.get("/price-history", async (req, res) => {
  const { symbol, period = "1mo" } = req.query as { symbol: string; period?: string };
  if (!symbol) return res.status(400).json({ error: "symbol is required" });

  const days = PERIOD_DAYS[period] || 30;
  const candles = generateCandles(symbol, days);
  return res.json(candles);
});

// GET /api/market/symbols  (the watchlist — only user's selected symbols, max 5)
router.get("/symbols", async (req, res) => {
  const configs = await db.select().from(agentConfigTable).limit(1);
  const strategy = configs[0]?.strategy || "momentum";
  const selected = await getSelectedSymbols();
  const all = getAllSymbols();
  const nameMap = new Map(all.map(s => [s.symbol, s.name]));
  const result = selected.map(sym => buildSymbolSnapshot(sym, nameMap.get(sym) ?? sym, strategy));
  return res.json(result);
});

// GET /api/market/all-symbols  (full universe for the picker)
router.get("/all-symbols", async (req, res) => {
  const configs = await db.select().from(agentConfigTable).limit(1);
  const strategy = configs[0]?.strategy || "momentum";
  const symbols = getAllSymbols();
  const result = symbols.map(({ symbol, name }) => buildSymbolSnapshot(symbol, name, strategy));
  return res.json(result);
});

// PUT /api/market/selected-symbols  (save user's selection, max 5)
router.put("/selected-symbols", async (req, res) => {
  const { symbols } = req.body as { symbols?: unknown };
  if (!Array.isArray(symbols) || !symbols.every(s => typeof s === "string")) {
    return res.status(400).json({ error: "symbols must be an array of strings" });
  }
  const all = new Set(getAllSymbols().map(s => s.symbol));
  const cleaned = Array.from(new Set(symbols.filter(s => all.has(s)))).slice(0, MAX_SELECTED);
  if (cleaned.length === 0) return res.status(400).json({ error: "select at least one valid symbol" });
  const configs = await db.select().from(agentConfigTable).limit(1);
  if (configs.length === 0) {
    await db.insert(agentConfigTable).values({ selectedSymbols: cleaned });
  } else {
    await db.update(agentConfigTable)
      .set({ selectedSymbols: cleaned, updatedAt: new Date() })
      .where(eq(agentConfigTable.id, configs[0].id));
  }
  return res.json({ selected: cleaned, max: MAX_SELECTED });
});

// POST /api/market/auto-select  (agent picks top 5 symbols)
//   body.mode = "auto" | "explorer" | "performance"
//     auto        → server chooses (performance once enough lessons exist, otherwise explorer)
//     explorer    → favors volatile + under-explored assets to gather more learning data
//     performance → favors symbols with the strongest historical ROI / win-rate
router.post("/auto-select", async (req, res) => {
  const rawMode = String((req.body?.mode ?? "auto") as string).toLowerCase();
  const requestedMode: "auto" | "explorer" | "performance" =
    rawMode === "explorer" || rawMode === "performance" ? rawMode : "auto";

  const configs = await db.select().from(agentConfigTable).limit(1);
  const strategy = configs[0]?.strategy || "momentum";
  const all = getAllSymbols();

  // ---- Per-symbol historical performance from realized trades (live + paper) ----
  const closedTrades = await db.select().from(tradesTable);
  const buyCostBySymbol = new Map<string, number>();
  const realizedPnlBySymbol = new Map<string, number>();
  const tradeCountBySymbol = new Map<string, number>();
  const winsBySymbol = new Map<string, number>();
  const lossesBySymbol = new Map<string, number>();
  for (const t of closedTrades) {
    tradeCountBySymbol.set(t.symbol, (tradeCountBySymbol.get(t.symbol) ?? 0) + 1);
    if (t.action === "BUY") {
      buyCostBySymbol.set(t.symbol, (buyCostBySymbol.get(t.symbol) ?? 0) + t.price * t.quantity);
    }
    if (t.pnl !== null && t.pnl !== undefined) {
      realizedPnlBySymbol.set(t.symbol, (realizedPnlBySymbol.get(t.symbol) ?? 0) + t.pnl);
      if (t.pnl > 0.005) winsBySymbol.set(t.symbol, (winsBySymbol.get(t.symbol) ?? 0) + 1);
      else if (t.pnl < -0.005) lossesBySymbol.set(t.symbol, (lossesBySymbol.get(t.symbol) ?? 0) + 1);
    }
  }
  const roiBySymbol = new Map<string, number>();
  for (const sym of buyCostBySymbol.keys()) {
    const cost = buyCostBySymbol.get(sym) ?? 0;
    const pnl = realizedPnlBySymbol.get(sym) ?? 0;
    if (cost > 0) roiBySymbol.set(sym, (pnl / cost) * 100);
  }
  const totalClosedSells = closedTrades.filter(t => t.action === "SELL" && t.pnl !== null).length;

  // Resolve "auto": once we have a meaningful sample of closed trades, lean on
  // performance; otherwise keep exploring.
  const effectiveMode: "explorer" | "performance" =
    requestedMode === "auto"
      ? totalClosedSells >= 25
        ? "performance"
        : "explorer"
      : requestedMode;

  const scored = all.map(({ symbol, name, volatility }) => {
    const snap = buildSymbolSnapshot(symbol, name, strategy);
    const indicators = getLatestIndicators(symbol);
    const { confidence } = generateTradingSignal(symbol, strategy, indicators, snap.currentPrice);
    const volScore = volatility * 100; // 0.045 → 4.5
    const roiPct = roiBySymbol.get(symbol) ?? 0;
    const wins = winsBySymbol.get(symbol) ?? 0;
    const losses = lossesBySymbol.get(symbol) ?? 0;
    const samples = wins + losses;
    const winRate = samples > 0 ? wins / samples : 0;
    const explorationBonus = 1 / Math.sqrt(1 + (tradeCountBySymbol.get(symbol) ?? 0));

    let score: number;
    if (effectiveMode === "performance") {
      // Reward proven winners. Demand at least a few samples before ranking high.
      const trustFactor = samples >= 5 ? 1 : samples / 5;
      score =
        roiPct * 0.55 +
        winRate * 100 * 0.25 * trustFactor +
        snap.changePercent * 0.10 +
        confidence * 100 * 0.10;
    } else {
      // Explorer: chase volatile, under-tested assets to broaden the lesson book.
      score =
        volScore * 0.50 +
        explorationBonus * 50 * 0.25 +
        Math.abs(snap.changePercent) * 0.15 +
        confidence * 100 * 0.10;
    }

    return {
      ...snap,
      confidence,
      volatility,
      roiPct: Math.round(roiPct * 100) / 100,
      winRate: Math.round(winRate * 10000) / 100,
      samples,
      score: Math.round(score * 100) / 100,
    };
  });
  scored.sort((a, b) => b.score - a.score);
  const top = scored.slice(0, MAX_SELECTED);
  const symbols = top.map(s => s.symbol);

  if (configs.length === 0) {
    await db.insert(agentConfigTable).values({ selectedSymbols: symbols });
  } else {
    await db.update(agentConfigTable)
      .set({ selectedSymbols: symbols, updatedAt: new Date() })
      .where(eq(agentConfigTable.id, configs[0].id));
  }

  return res.json({
    selected: symbols,
    max: MAX_SELECTED,
    mode: effectiveMode,
    requestedMode,
    rationale: top.map(t => ({
      symbol: t.symbol,
      name: t.name,
      changePercent: t.changePercent,
      volatility: t.volatility,
      roiPct: t.roiPct,
      winRate: t.winRate,
      samples: t.samples,
      confidence: t.confidence,
      signal: t.signal,
      score: Math.round(t.score * 100) / 100,
    })),
  });
});

// GET /api/market/indicators
router.get("/indicators", async (req, res) => {
  const { symbol } = req.query as { symbol: string };
  if (!symbol) return res.status(400).json({ error: "symbol is required" });

  const indicators = getLatestIndicators(symbol);
  return res.json(indicators);
});

export default router;
