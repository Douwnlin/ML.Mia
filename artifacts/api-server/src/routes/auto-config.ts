import { Router, type IRouter } from "express";
import {
  runAutoConfigCycle,
  getAutoConfigStatus,
  getAutoConfigHistory,
  computeRecentPerf,
  clearUserOverrides,
} from "../lib/auto-config.js";
import { getOrInitAgentConfig } from "../lib/agent-config.js";

const router: IRouter = Router();

/**
 * GET /api/config/auto-config?mode=paper&limit=20
 * Returns: enabled flag, aggressiveness, last run, user overrides, current
 * performance baseline per mode, and the most recent applied/reverted changes.
 */
router.get("/", async (req, res) => {
  const limitRaw = Number((req.query.limit as string) ?? 30);
  const limit = Number.isFinite(limitRaw) ? Math.max(1, Math.min(200, limitRaw)) : 30;
  try {
    const cfg = await getOrInitAgentConfig();
    const [perfPaper, perfLive, history, status] = await Promise.all([
      computeRecentPerf("paper"),
      computeRecentPerf("live"),
      getAutoConfigHistory(limit),
      Promise.resolve(getAutoConfigStatus()),
    ]);
    return res.json({
      enabled: !!cfg.autoConfigEnabled,
      aggressiveness: cfg.autoConfigAggressiveness ?? 0.3,
      lastRunAt: cfg.autoConfigLastRunAt ? cfg.autoConfigLastRunAt.toISOString() : null,
      userOverrides: cfg.autoConfigUserOverrides ?? [],
      currentValues: {
        minConfidenceToBuyPaper: cfg.minConfidenceToBuyPaper,
        minConfidenceToBuyLive: cfg.minConfidenceToBuyLive,
      },
      performance: { paper: perfPaper, live: perfLive },
      history,
      status,
    });
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err);
    return res.status(500).json({ error: "auto_config_read_failed", message: msg });
  }
});

/** POST /api/config/auto-config/run — manual cycle trigger. */
router.post("/run", async (req, res) => {
  const mode = (req.body?.mode === "live" ? "live" : "paper") as "paper" | "live";
  try {
    const result = await runAutoConfigCycle(mode);
    return res.json(result);
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err);
    return res.status(500).json({ error: "auto_config_run_failed", message: msg });
  }
});

/** POST /api/config/auto-config/clear-overrides — release fields back to AI control. */
router.post("/clear-overrides", async (req, res) => {
  const fields = Array.isArray(req.body?.fields) ? (req.body.fields as string[]) : undefined;
  try {
    const cleared = await clearUserOverrides(fields);
    return res.json({ cleared });
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err);
    return res.status(500).json({ error: "auto_config_clear_failed", message: msg });
  }
});

export default router;
