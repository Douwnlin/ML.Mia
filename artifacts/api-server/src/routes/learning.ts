import { Router } from "express";
import { getAllBucketStats, getOptimalTpSl, invalidateExitOptimizerCache } from "../lib/exit-optimizer.js";
import { computeBestExpectancy } from "../lib/expectancy-optimizer.js";

const router = Router();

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
