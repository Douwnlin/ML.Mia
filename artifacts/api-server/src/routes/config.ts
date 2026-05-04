import { Router, type IRouter } from "express";
import {
  getOrInitAgentConfig,
  validateConfigPatch,
  applyConfigPatch,
  serializeConfigForApi,
} from "../lib/agent-config.js";
import { invalidateLearningFlags } from "../lib/learning-control.js";
import { CONFIG_FIELDS, CONFIG_GROUPS } from "@workspace/shared";

const router: IRouter = Router();

router.get("/", async (_req, res) => {
  try {
    const c = await getOrInitAgentConfig();
    return res.json(serializeConfigForApi(c));
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err);
    return res.status(500).json({ error: "config_read_failed", message: msg });
  }
});

router.get("/schema", (_req, res) => {
  return res.json({ groups: CONFIG_GROUPS, fields: CONFIG_FIELDS });
});

router.post("/", async (req, res) => {
  const patch = (req.body ?? {}) as Record<string, unknown>;
  if (typeof patch !== "object" || Array.isArray(patch)) {
    return res.status(400).json({ error: "invalid_body", message: "body must be a JSON object" });
  }

  const errors = validateConfigPatch(patch);
  if (errors.length > 0) {
    return res.status(400).json({ error: "validation_failed", errors });
  }

  try {
    const updated = await applyConfigPatch(patch, "POST /api/config");
    invalidateLearningFlags();
    return res.json(serializeConfigForApi(updated));
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err);
    return res.status(500).json({ error: "config_write_failed", message: msg });
  }
});

export default router;
