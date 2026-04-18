import { Router } from "express";
import { db } from "@workspace/db";
import { tradesTable, positionsTable, portfolioSnapshotsTable, securedEarningsTable } from "@workspace/db";
import { desc, eq, and } from "drizzle-orm";
import { getCurrentPrice } from "../lib/trading-engine.js";

const router = Router();

const INITIAL_CASH = 0;

// GET /api/portfolio/overview — live funds only
router.get("/overview", async (req, res) => {
  const trades = await db.select().from(tradesTable)
    .where(eq(tradesTable.mode, "live"))
    .orderBy(desc(tradesTable.timestamp));
  const positions = await db.select().from(positionsTable)
    .where(eq(positionsTable.mode, "live"));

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

  const earningsRows = await db.select().from(securedEarningsTable).where(eq(securedEarningsTable.mode, "live"));
  const securedEarnings = Math.round(earningsRows.reduce((s, e) => s + e.amount, 0) * 100) / 100;

  const cashBalance = Math.round((INITIAL_CASH - buyCost + sellReceipts - securedEarnings) * 100) / 100;

  const totalValue = Math.round((cashBalance + positionValue) * 100) / 100;
  const totalPnl = Math.round((closedPnl + unrealizedPnl) * 100) / 100;
  const totalPnlPercent = INITIAL_CASH > 0 ? Math.round((totalPnl / INITIAL_CASH) * 10000) / 100 : 0;

  const todayTrades = trades.filter(t => {
    const d = new Date(t.timestamp);
    return d.toDateString() === new Date().toDateString();
  });
  const dayPnl = Math.round(todayTrades.reduce((s, t) => s + (t.pnl || 0), 0) * 100) / 100;
  const dayPnlPercent = INITIAL_CASH > 0 ? Math.round((dayPnl / INITIAL_CASH) * 10000) / 100 : 0;

  const closedTrades = trades.filter(t => t.pnl !== null);
  const winningTrades = closedTrades.filter(t => (t.pnl ?? 0) > 0);
  const winRate = closedTrades.length > 0 ? Math.round((winningTrades.length / closedTrades.length) * 10000) / 100 : 0;

  const returns = closedTrades.map(t => ((t.pnl ?? 0) / (t.price * t.quantity)) || 0);
  const avgReturn = returns.length > 0 ? returns.reduce((a, b) => a + b, 0) / returns.length : 0;
  const stdReturn = returns.length > 1 ? Math.sqrt(returns.reduce((a, b) => a + Math.pow(b - avgReturn, 2), 0) / returns.length) : 0.01;
  const sharpeRatio = Math.round((avgReturn / stdReturn) * Math.sqrt(252) * 100) / 100;

  const maxDrawdown = Math.max(0, -Math.min(totalPnlPercent, 0));

  return res.json({
    cashBalance,
    securedEarnings,
    totalValue: Math.round((totalValue + securedEarnings) * 100) / 100,
    totalPnl,
    totalPnlPercent,
    dayPnl,
    dayPnlPercent,
    winRate,
    totalTrades: trades.filter(t => t.action !== "HOLD").length,
    openPositions: positions.length,
    sharpeRatio: isFinite(sharpeRatio) ? sharpeRatio : 0,
    maxDrawdown: Math.round(maxDrawdown * 100) / 100,
  });
});

// GET /api/portfolio/earnings — secured earnings ledger (live)
router.get("/earnings", async (_req, res) => {
  const rows = await db.select().from(securedEarningsTable)
    .where(eq(securedEarningsTable.mode, "live"))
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

// GET /api/portfolio/positions — live positions only
router.get("/positions", async (req, res) => {
  const positions = await db.select().from(positionsTable)
    .where(eq(positionsTable.mode, "live"));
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

// GET /api/portfolio/performance
router.get("/performance", async (req, res) => {
  const snapshots = await db.select().from(portfolioSnapshotsTable).orderBy(portfolioSnapshotsTable.date);
  return res.json(snapshots.map(s => ({
    date: s.date,
    portfolioValue: s.portfolioValue,
    benchmarkValue: s.benchmarkValue,
    dailyReturn: s.dailyReturn,
  })));
});

// POST /api/portfolio/sell — manual sell of a held position (live mode)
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
    .where(and(eq(positionsTable.symbol, symbol), eq(positionsTable.mode, "live")));
  const position = positions[0];
  if (!position) {
    return res.status(404).json({ error: `No live position for ${symbol}` });
  }
  if (qty > position.quantity) {
    return res.status(400).json({ error: `Quantity (${qty}) exceeds holding (${position.quantity})` });
  }

  const price = getCurrentPrice(symbol);
  const sellQty = Math.min(position.quantity, Math.round(qty * 1e8) / 1e8);
  const pnl = Math.round((price - position.avgCost) * sellQty * 100) / 100;

  if (sellQty >= position.quantity) {
    await db.delete(positionsTable)
      .where(and(eq(positionsTable.symbol, symbol), eq(positionsTable.mode, "live")));
  } else {
    await db.update(positionsTable)
      .set({ quantity: position.quantity - sellQty })
      .where(and(eq(positionsTable.symbol, symbol), eq(positionsTable.mode, "live")));
  }

  const [trade] = await db.insert(tradesTable).values({
    symbol,
    action: "SELL",
    quantity: sellQty,
    price,
    confidence: 1,
    pnl,
    strategy: "manual",
    reasoning: `[MANUAL] User sold ${sellQty} ${symbol} @ ${price}`,
    mode: "live",
  }).returning();

  if (pnl > 0) {
    await db.insert(securedEarningsTable).values({
      mode: "live", amount: pnl, symbol, source: "manual-sell", tradeId: trade.id,
    });
  }

  return res.json({
    tradeId: `TRD-${String(trade.id).padStart(6, "0")}`,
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

export default router;
