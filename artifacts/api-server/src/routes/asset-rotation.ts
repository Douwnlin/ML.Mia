import { Router, type IRouter } from "express";
import { maybeRefresh, getSnapshot, refreshSnapshot, type Mode } from "../lib/asset-rotation.js";
import { getSelectedSymbolsFor } from "./market.js";

const router: IRouter = Router();

function parseMode(raw: unknown): Mode {
  return raw === "live" ? "live" : "paper";
}

router.get("/snapshot", async (req, res) => {
  const mode = parseMode(req.query.mode);
  const universe = await getSelectedSymbolsFor(mode);
  const snap = await maybeRefresh(mode, universe);
  res.json({ snapshot: snap, cached: getSnapshot(mode) !== null });
});

router.post("/refresh", async (req, res) => {
  const mode = parseMode(req.body?.mode ?? req.query.mode);
  const universe = await getSelectedSymbolsFor(mode);
  const snap = await refreshSnapshot(mode, universe);
  res.json({ snapshot: snap });
});

export default router;
