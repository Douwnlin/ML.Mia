import { Router, type IRouter } from "express";
import { maybeRefresh, getSnapshot, refreshSnapshot, clearDisabled, type Mode } from "../lib/asset-rotation.js";
import { getSelectedSymbolsFor } from "./market.js";

const router: IRouter = Router();

function parseMode(raw: unknown): Mode {
  return raw === "live" ? "live" : "paper";
}

router.get("/snapshot", async (req, res) => {
  const mode = parseMode(req.query.mode);
  const universe = await getSelectedSymbolsFor(mode);
  // Always recompute on a panel read — TTL caching is for the BUY-gate hot path, not the UI.
  const snap = await refreshSnapshot(mode, universe);
  res.json({ snapshot: snap, cached: getSnapshot(mode) !== null });
});

router.post("/refresh", async (req, res) => {
  const mode = parseMode(req.body?.mode ?? req.query.mode);
  const universe = await getSelectedSymbolsFor(mode);
  const snap = await refreshSnapshot(mode, universe);
  res.json({ snapshot: snap });
});

// POST /api/asset-rotation/reset-disabled?mode=paper
// Manually clears all cooldown-disabled symbols. Symbols that STILL trip the
// loss-streak / drawdown rules will be re-disabled on the very next refresh
// (this is by design — it's a reset, not a rule change).
router.post("/reset-disabled", async (req, res) => {
  const mode = parseMode(req.body?.mode ?? req.query.mode);
  const { cleared } = await clearDisabled(mode);
  const universe = await getSelectedSymbolsFor(mode);
  const snap = await refreshSnapshot(mode, universe);
  res.json({ cleared, snapshot: snap });
});

export default router;
