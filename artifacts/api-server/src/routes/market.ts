import { Router } from "express";
import { generateCandles, getLatestIndicators, generateTradingSignal, getCurrentPrice, getAllSymbols } from "../lib/trading-engine.js";
import { db } from "@workspace/db";
import { agentConfigTable } from "@workspace/db";

const router = Router();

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

// GET /api/market/symbols
router.get("/symbols", async (req, res) => {
  const configs = await db.select().from(agentConfigTable).limit(1);
  const strategy = configs[0]?.strategy || "momentum";

  const symbols = getAllSymbols();
  const result = symbols.map(({ symbol, name }) => {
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
  });

  return res.json(result);
});

// GET /api/market/indicators
router.get("/indicators", async (req, res) => {
  const { symbol } = req.query as { symbol: string };
  if (!symbol) return res.status(400).json({ error: "symbol is required" });

  const indicators = getLatestIndicators(symbol);
  return res.json(indicators);
});

export default router;
