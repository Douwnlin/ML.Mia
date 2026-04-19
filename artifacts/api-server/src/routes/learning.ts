import { Router } from "express";
import { db, strategyMemoryTable, tradeLessonsTable } from "@workspace/db";
import { eq, desc, and } from "drizzle-orm";
import {
  getMemoryByMode,
  getOverallLearningStats,
  getRecentLessons,
  backfillFromTrades,
  detectRegime,
} from "../lib/self-learning.js";
import { getLatestIndicators, getCurrentPrice } from "../lib/trading-engine.js";

const router = Router();

// GET /api/learning/stats?mode=paper|live
router.get("/stats", async (req, res) => {
  const mode = (req.query.mode === "live" ? "live" : "paper") as "live" | "paper";
  const stats = await getOverallLearningStats(mode);
  res.json(stats);
});

// GET /api/learning/memory?mode=paper|live
router.get("/memory", async (req, res) => {
  const mode = req.query.mode === "live" ? "live" : "paper";
  const entries = await getMemoryByMode(mode);
  res.json({ mode, entries });
});

// GET /api/learning/lessons?mode=paper|live&limit=50
router.get("/lessons", async (req, res) => {
  const mode = req.query.mode === "live" ? "live" : req.query.mode === "paper" ? "paper" : undefined;
  const limit = Math.min(parseInt(String(req.query.limit ?? "50")) || 50, 200);
  const lessons = await getRecentLessons(limit, mode);
  res.json({ mode: mode ?? "all", lessons });
});

// GET /api/learning/regime/:symbol — current detected regime for a symbol
router.get("/regime/:symbol", async (req, res) => {
  const symbol = req.params.symbol.toUpperCase();
  const ind = getLatestIndicators(symbol);
  const price = getCurrentPrice(symbol);
  const regime = detectRegime(ind, price);
  res.json({ symbol, price, regime });
});

// POST /api/learning/backfill — seed memory from existing closed trades (one-time)
router.post("/backfill", async (req, res) => {
  const mode = (req.body?.mode === "live" ? "live" : "paper") as "live" | "paper";
  const count = await backfillFromTrades(mode);
  res.json({ mode, importedFromTrades: count });
});

// POST /api/learning/reset — wipe all memory & lessons (start fresh)
router.post("/reset", async (req, res) => {
  const mode = req.body?.mode;
  if (mode === "live" || mode === "paper") {
    await db.delete(strategyMemoryTable).where(eq(strategyMemoryTable.mode, mode));
    await db.delete(tradeLessonsTable).where(eq(tradeLessonsTable.mode, mode));
    return res.json({ ok: true, mode, scope: "single-mode" });
  }
  await db.delete(strategyMemoryTable);
  await db.delete(tradeLessonsTable);
  res.json({ ok: true, scope: "all" });
});

export default router;
