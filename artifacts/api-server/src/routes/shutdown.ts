import { Router } from "express";
import { getShutdownState } from "../lib/graceful-shutdown.js";

const router = Router();

router.get("/status", (_req, res) => {
  res.json({
    live: getShutdownState("live"),
    paper: getShutdownState("paper"),
  });
});

export default router;
