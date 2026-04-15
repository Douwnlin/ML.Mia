import { Router } from "express";
import { db } from "@workspace/db";
import { tradesTable, positionsTable, portfolioSnapshotsTable } from "@workspace/db";
import { desc, eq } from "drizzle-orm";
import { getCurrentPrice } from "../lib/trading-engine.js";

const router = Router();

const INITIAL_CASH = 100000;

// GET /api/portfolio/overview
router.get("/overview", async (req, res) => {
  const trades = await db.select().from(tradesTable).orderBy(desc(tradesTable.timestamp));
  const positions = await db.select().from(positionsTable);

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
  const cashBalance = Math.round((INITIAL_CASH - buyCost + sellReceipts) * 100) / 100;

  const totalValue = Math.round((cashBalance + positionValue) * 100) / 100;
  const totalPnl = Math.round((closedPnl + unrealizedPnl) * 100) / 100;
  const totalPnlPercent = Math.round((totalPnl / INITIAL_CASH) * 10000) / 100;

  const todayTrades = trades.filter(t => {
    const d = new Date(t.timestamp);
    const now = new Date();
    return d.toDateString() === now.toDateString();
  });
  const dayPnl = Math.round(todayTrades.reduce((s, t) => s + (t.pnl || 0), 0) * 100) / 100;
  const dayPnlPercent = Math.round((dayPnl / INITIAL_CASH) * 10000) / 100;

  const closedTrades = trades.filter(t => t.pnl !== null);
  const winningTrades = closedTrades.filter(t => (t.pnl ?? 0) > 0);
  const winRate = closedTrades.length > 0 ? Math.round((winningTrades.length / closedTrades.length) * 10000) / 100 : 0;

  const returns = closedTrades.map(t => ((t.pnl ?? 0) / (t.price * t.quantity)) || 0);
  const avgReturn = returns.length > 0 ? returns.reduce((a, b) => a + b, 0) / returns.length : 0;
  const stdReturn = returns.length > 1 ? Math.sqrt(returns.reduce((a, b) => a + Math.pow(b - avgReturn, 2), 0) / returns.length) : 0.01;
  const sharpeRatio = Math.round((avgReturn / stdReturn) * Math.sqrt(252) * 100) / 100;

  // Simple max drawdown from snapshots or estimate
  const maxDrawdown = Math.max(0, -Math.min(totalPnlPercent, 0));

  return res.json({
    cashBalance,
    totalValue,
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

// GET /api/portfolio/positions
router.get("/positions", async (req, res) => {
  const positions = await db.select().from(positionsTable);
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

export default router;
