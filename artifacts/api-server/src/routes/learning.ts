import { Router } from "express";
import { getAllBucketStats, getOptimalTpSl, invalidateExitOptimizerCache } from "../lib/exit-optimizer.js";
import { computeBestExpectancy } from "../lib/expectancy-optimizer.js";
import {
  listParamChanges,
  revertParamChange,
  isLearningEnabled,
  getLearningAggressiveness,
} from "../lib/learning-control.js";
import { listOverrides, setOverride, clearOverride } from "../lib/parameter-overrides.js";
import { recomputeConfidenceThreshold, getCurrentThreshold } from "../lib/threshold-optimizer.js";
import { db, strategyMemoryTable, tradeLessonsTable } from "@workspace/db";
import { eq } from "drizzle-orm";
import {
  getMemoryByMode,
  getOverallLearningStats,
  getRecentLessons,
  backfillFromTrades,
  detectRegime,
} from "../lib/self-learning.js";
import { getLatestIndicators, getCurrentPrice } from "../lib/trading-engine.js";
import { getPwinModelSummary, trainPwinModel, getMinPwinThreshold, setMinPwinThreshold } from "../lib/pwin-model.js";
import { predictNextRegime, rebuildRegimePredictor } from "../lib/regime-predictor.js";

const router = Router();

function parseMode(m: unknown): "live" | "paper" {
  return m === "live" ? "live" : "paper";
}

// GET /api/learning/pwin-model?mode=paper
router.get("/pwin-model", async (req, res) => {
  const mode = parseMode(req.query.mode);
  const summary = await getPwinModelSummary(mode);
  const minPwin = await getMinPwinThreshold(mode);
  res.json({ mode, minPwinThreshold: minPwin, model: summary });
});

// POST /api/learning/pwin-model/retrain { mode }
router.post("/pwin-model/retrain", async (req, res) => {
  const mode = parseMode(req.body?.mode ?? req.query.mode);
  const result = await trainPwinModel(mode);
  res.json({ mode, result });
});

// POST /api/learning/pwin-model/threshold { mode, value }
router.post("/pwin-model/threshold", async (req, res) => {
  const mode = parseMode(req.body?.mode);
  const raw = req.body?.value ?? req.body?.threshold;
  const value = Number(raw);
  if (!Number.isFinite(value) || value < 0 || value > 1) {
    return res.status(400).json({ error: "value must be 0..1" });
  }
  await setMinPwinThreshold(mode, value, "manual");
  return res.json({ ok: true, mode, value });
});

// GET /api/learning/regime-prediction?mode=paper&current=volatile
router.get("/regime-prediction", async (req, res) => {
  const mode = parseMode(req.query.mode);
  const current = String(req.query.current ?? "unknown");
  const result = await predictNextRegime(mode, current);
  res.json(result);
});

// POST /api/learning/regime-prediction/rebuild { mode }
router.post("/regime-prediction/rebuild", async (req, res) => {
  const mode = parseMode(req.body?.mode ?? req.query.mode);
  const result = await rebuildRegimePredictor(mode);
  res.json({ mode, ...result });
});

// GET /api/learning/stats?mode=paper|live|all
router.get("/stats", async (req, res) => {
  const m = req.query.mode;
  const mode = (m === "live" ? "live" : m === "all" ? "all" : "paper") as "live" | "paper" | "all";
  const stats = await getOverallLearningStats(mode as never);
  res.json(stats);
});

// GET /api/learning/memory?mode=paper|live|all
router.get("/memory", async (req, res) => {
  const m = req.query.mode;
  const mode = m === "live" ? "live" : m === "all" ? "all" : "paper";
  const entries = await getMemoryByMode(mode as never);
  res.json({ mode, entries });
});

// GET /api/learning/lessons?mode=paper|live|all&limit=50
router.get("/lessons", async (req, res) => {
  const m = req.query.mode;
  const mode = m === "live" ? "live" : m === "paper" ? "paper" : undefined;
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

// POST /api/learning/backfill — seed memory from existing closed trades
router.post("/backfill", async (req, res) => {
  const mode = (req.body?.mode === "live" ? "live" : "paper") as "live" | "paper";
  const count = await backfillFromTrades(mode);
  res.json({ mode, importedFromTrades: count });
});

// POST /api/learning/reset — wipe memory & lessons
router.post("/reset", async (req, res) => {
  const mode = req.body?.mode;
  if (mode === "live" || mode === "paper") {
    await db.delete(strategyMemoryTable).where(eq(strategyMemoryTable.mode, mode));
    await db.delete(tradeLessonsTable).where(eq(tradeLessonsTable.mode, mode));
    return res.json({ ok: true, mode, scope: "single-mode" });
  }
  await db.delete(strategyMemoryTable);
  await db.delete(tradeLessonsTable);
  return res.json({ ok: true, scope: "all" });
});

// Master learning status (kill switch + aggressiveness).
router.get("/status", async (_req, res) => {
  const [enabled, aggressiveness] = await Promise.all([isLearningEnabled(), getLearningAggressiveness()]);
  res.json({ enabled, aggressiveness });
});

// Audit log of automatic parameter changes (and reverts).
router.get("/changes", async (req, res) => {
  const limit = Math.min(500, Math.max(1, parseInt(String(req.query.limit ?? "100"), 10) || 100));
  const scope = typeof req.query.scope === "string" && req.query.scope ? req.query.scope : undefined;
  const rows = await listParamChanges(limit, scope);
  res.json({
    changes: rows.map(r => ({
      id: r.id,
      scope: r.scope,
      paramKey: r.paramKey,
      oldValue: r.oldValue,
      newValue: r.newValue,
      reason: r.reason,
      source: r.source,
      status: r.status,
      metadata: r.metadata,
      createdAt: r.createdAt.toISOString(),
      revertedAt: r.revertedAt?.toISOString() ?? null,
    })),
  });
});

// ----- Confidence-threshold optimizer (Phase B) -----
router.get("/threshold", async (req, res) => {
  const mode = (req.query.mode === "live" ? "live" : "paper") as "live" | "paper";
  const dry = req.query.dryRun === "1";
  const current = await getCurrentThreshold(mode);
  if (dry) {
    const analysis = await recomputeConfidenceThreshold(mode, { dryRun: true });
    return res.json({ ...analysis, current });
  }
  return res.json({ mode, current });
});

router.post("/threshold/recompute", async (req, res) => {
  const mode = (req.body?.mode === "live" ? "live" : "paper") as "live" | "paper";
  const r = await recomputeConfidenceThreshold(mode);
  res.json(r);
});

// ----- Parameter overrides -----
router.get("/overrides", async (_req, res) => {
  const rows = await listOverrides();
  res.json({
    overrides: rows.map(r => ({
      id: r.id, scope: r.scope, paramKey: r.paramKey,
      pinnedValue: r.pinnedValue, pinnedUntil: r.pinnedUntil?.toISOString() ?? null,
      reason: r.reason, createdAt: r.createdAt.toISOString(),
    })),
  });
});

router.post("/overrides", async (req, res) => {
  const { scope, paramKey, pinnedValue, pinnedUntilMs, pinForMs, reason } = req.body ?? {};
  if (typeof scope !== "string" || typeof paramKey !== "string") return res.status(400).json({ error: "scope+paramKey required" });
  let absExpiry: number | null = null;
  if (typeof pinnedUntilMs === "number") absExpiry = pinnedUntilMs;
  else if (typeof pinForMs === "number" && pinForMs > 0) absExpiry = Date.now() + pinForMs;
  const r = await setOverride({ scope, paramKey, pinnedValue, pinnedUntilMs: absExpiry, reason: typeof reason === "string" ? reason : "manual override" });
  return res.json({ ok: true, override: { id: r.id, scope: r.scope, paramKey: r.paramKey, pinnedValue: r.pinnedValue, pinnedUntil: r.pinnedUntil?.toISOString() ?? null } });
});

router.delete("/overrides", async (req, res) => {
  const scope = String(req.query.scope ?? "");
  const paramKey = String(req.query.paramKey ?? "");
  if (!scope || !paramKey) return res.status(400).json({ error: "scope+paramKey required" });
  const ok = await clearOverride(scope, paramKey);
  return res.json({ ok });
});

router.post("/changes/:id/revert", async (req, res) => {
  const id = parseInt(req.params.id, 10);
  if (!Number.isFinite(id)) return res.status(400).json({ error: "invalid id" });
  const reason = (req.body?.reason as string | undefined) ?? "manual revert";
  const result = await revertParamChange(id, reason);
  if (!result.ok) return res.status(404).json({ error: "change not found" });
  invalidateExitOptimizerCache(); // force optimizer to re-read on next call
  return res.json({ ok: true });
});

// Per-bucket learned TP/SL with sample stats.
router.get("/exit-stats", async (_req, res) => {
  const buckets = await getAllBucketStats();
  res.json({
    buckets,
    minSamplesForLearned: 20,
    note: "TP set at p70 MFE, SL at p80 MAE (regime-overlay applied). Falls back to fixed grade table when samples < 20.",
  });
});

// Grid-search expectancy optimizer.
router.get("/expectancy", async (req, res) => {
  const lookback = Math.min(1000, Math.max(20, parseInt(String(req.query.lookback ?? "200"), 10) || 200));
  const result = await computeBestExpectancy(lookback);
  res.json(result);
});

// Lookup helper for a specific (grade, regime).
router.get("/optimal-tp-sl", async (req, res) => {
  const grade = (req.query.grade as string | undefined) ?? null;
  const regime = (req.query.regime as string | undefined) ?? null;
  const result = await getOptimalTpSl(grade, regime);
  res.json({ grade, regime, ...result });
});

router.post("/refresh", async (_req, res) => {
  invalidateExitOptimizerCache();
  res.json({ ok: true });
});

export default router;
