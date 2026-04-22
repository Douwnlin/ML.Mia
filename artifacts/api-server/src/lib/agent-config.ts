import { db, agentConfigTable } from "@workspace/db";
import { eq } from "drizzle-orm";
import { logger } from "./logger.js";

export type AgentConfigRow = typeof agentConfigTable.$inferSelect;

/**
 * The subset of agent configuration that is forwarded to the external MIA
 * brain. Only behavior-relevant knobs go here — secrets (Coinbase keys,
 * model URL) and persistence-only fields (updatedAt, id) are intentionally
 * excluded so the brain receives nothing it shouldn't see.
 *
 * All fields are guaranteed to be in valid ranges (clamped by buildBrainConfig).
 */
export interface BrainConfig {
  strategy: string;
  riskTolerance: string;
  stopLossPercent: number;
  takeProfitPercent: number;
  maxPositionSize: number;
  maxConcurrentTrades: number;
  tradeSizePercent: number | null;
  adaptiveTpSl: boolean;
  learningEnabled: boolean;
  learningAggressiveness: number;
  minConfidenceToBuy: number;
  rebalanceInterval: string;
  executionTiming: string;
  mode: "paper" | "live";
}

/**
 * Safe defaults used when the agent_config row is missing/empty or when the
 * brain is called without a resolved config (e.g. health probe). These mirror
 * the column defaults declared in the schema so behaviour is identical to a
 * freshly-initialized config row.
 */
export const SAFE_BRAIN_DEFAULTS: Omit<BrainConfig, "mode"> = {
  strategy: "momentum",
  riskTolerance: "medium",
  stopLossPercent: 5,
  takeProfitPercent: 15,
  maxPositionSize: 10000,
  maxConcurrentTrades: 5,
  tradeSizePercent: null,
  adaptiveTpSl: false,
  learningEnabled: true,
  learningAggressiveness: 0.5,
  minConfidenceToBuy: 0,
  rebalanceInterval: "1h",
  executionTiming: "auto",
};

const STRATEGIES = new Set(["auto", "momentum", "mean_reversion", "breakout", "swing", "scalping"]);
const RISK = new Set(["auto", "low", "medium", "high"]);
const REBAL = new Set(["1m", "5m", "15m", "1h", "4h", "1d"]);
const TIMING = new Set(["auto", "2s", "5s", "15s", "1m", "5m", "15m", "1h"]);

const clamp = (n: number, lo: number, hi: number) => Math.min(Math.max(n, lo), hi);

export function safeBrainConfig(mode: "paper" | "live"): BrainConfig {
  return { ...SAFE_BRAIN_DEFAULTS, mode };
}

export function buildBrainConfig(
  row: AgentConfigRow | null | undefined,
  mode: "paper" | "live",
): BrainConfig {
  if (!row) return safeBrainConfig(mode);
  const rawMin = mode === "live" ? row.minConfidenceToBuyLive : row.minConfidenceToBuyPaper;
  return {
    mode,
    strategy: typeof row.strategy === "string" && STRATEGIES.has(row.strategy)
      ? row.strategy : SAFE_BRAIN_DEFAULTS.strategy,
    riskTolerance: typeof row.riskTolerance === "string" && RISK.has(row.riskTolerance)
      ? row.riskTolerance : SAFE_BRAIN_DEFAULTS.riskTolerance,
    stopLossPercent: clamp(
      Number(row.stopLossPercent ?? SAFE_BRAIN_DEFAULTS.stopLossPercent), 0.1, 35,
    ),
    takeProfitPercent: clamp(
      Number(row.takeProfitPercent ?? SAFE_BRAIN_DEFAULTS.takeProfitPercent), 0.1, 50,
    ),
    maxPositionSize: clamp(
      Number(row.maxPositionSize ?? SAFE_BRAIN_DEFAULTS.maxPositionSize), 0, 1_000_000,
    ),
    maxConcurrentTrades: clamp(
      Math.floor(Number(row.maxConcurrentTrades ?? SAFE_BRAIN_DEFAULTS.maxConcurrentTrades)), 1, 6,
    ),
    tradeSizePercent: row.tradeSizePercent != null && Number.isFinite(row.tradeSizePercent)
      ? clamp(Number(row.tradeSizePercent), 0.01, 100)
      : null,
    adaptiveTpSl: !!row.adaptiveTpSl,
    learningEnabled: row.learningEnabled !== false,
    learningAggressiveness: clamp(
      Number(row.learningAggressiveness ?? 0.5), 0, 1,
    ),
    minConfidenceToBuy: clamp(Number(rawMin ?? 0), 0, 1),
    rebalanceInterval: typeof row.rebalanceInterval === "string" && REBAL.has(row.rebalanceInterval)
      ? row.rebalanceInterval : SAFE_BRAIN_DEFAULTS.rebalanceInterval,
    executionTiming: typeof row.executionTiming === "string" && TIMING.has(row.executionTiming)
      ? row.executionTiming : SAFE_BRAIN_DEFAULTS.executionTiming,
  };
}

export interface ValidationError { field: string; message: string; }

export function validateConfigPatch(patch: Record<string, unknown>): ValidationError[] {
  const errs: ValidationError[] = [];
  // Strict numeric range check. Reject non-numeric inputs (e.g. strings, bools)
  // — do NOT silently coerce, so the brain only ever sees values the user
  // actually meant to send.
  const numRange = (k: string, lo: number, hi: number, opts: { int?: boolean } = {}) => {
    if (!(k in patch)) return;
    const v = patch[k];
    if (v === null || v === "" || v === undefined) return;
    if (typeof v !== "number" || !Number.isFinite(v) || v < lo || v > hi) {
      errs.push({ field: k, message: `must be a number in [${lo}, ${hi}]` });
      return;
    }
    if (opts.int && !Number.isInteger(v)) {
      errs.push({ field: k, message: `must be an integer in [${lo}, ${hi}]` });
    }
  };
  // Strict boolean check — "false" / 0 / "" must not be silently coerced to a
  // boolean (e.g. `enabled: "false"` would otherwise turn the engine ON).
  const boolField = (k: string) => {
    if (!(k in patch)) return;
    if (typeof patch[k] !== "boolean") {
      errs.push({ field: k, message: "must be a boolean (true|false)" });
    }
  };
  boolField("enabled");
  boolField("adaptiveTpSl");
  boolField("learningEnabled");
  boolField("autoConfigEnabled");
  boolField("assetRotationEnabled");
  boolField("assetRotationAutoSwap");
  numRange("stopLossPercent", 0.1, 35);
  numRange("takeProfitPercent", 0.1, 50);
  numRange("maxPositionSize", 0, 1_000_000);
  numRange("maxConcurrentTrades", 1, 6, { int: true });
  numRange("learningAggressiveness", 0, 1);
  numRange("minConfidenceToBuyLive", 0, 1);
  numRange("minConfidenceToBuyPaper", 0, 1);
  numRange("autoConfigAggressiveness", 0, 1);
  numRange("assetRotationMaxActive", 1, 50, { int: true });
  numRange("assetRotationCoreSlots", 1, 50, { int: true });
  numRange("assetRotationIntervalSec", 10, 86400, { int: true });
  numRange("assetRotationDisableCooldownSec", 60, 86400, { int: true });
  numRange("assetRotationLossStreak", 1, 100, { int: true });
  numRange("assetRotationDrawdownPct", 0, 100);
  numRange("assetRotationStickyBonus", 0, 1);
  numRange("assetRotationLookbackTrades", 1, 1000, { int: true });
  if (patch.tradeSizePercent !== undefined && patch.tradeSizePercent !== null && patch.tradeSizePercent !== "") {
    const n = Number(patch.tradeSizePercent);
    if (!Number.isFinite(n) || n <= 0 || n > 100) {
      errs.push({ field: "tradeSizePercent", message: "must be in (0, 100] or null" });
    }
  }
  if (patch.strategy !== undefined && typeof patch.strategy === "string" && !STRATEGIES.has(patch.strategy)) {
    errs.push({ field: "strategy", message: `must be one of: ${[...STRATEGIES].join(", ")}` });
  }
  if (patch.riskTolerance !== undefined && typeof patch.riskTolerance === "string" && !RISK.has(patch.riskTolerance)) {
    errs.push({ field: "riskTolerance", message: `must be one of: ${[...RISK].join(", ")}` });
  }
  if (patch.rebalanceInterval !== undefined && typeof patch.rebalanceInterval === "string" && !REBAL.has(patch.rebalanceInterval)) {
    errs.push({ field: "rebalanceInterval", message: `must be one of: ${[...REBAL].join(", ")}` });
  }
  if (patch.executionTiming !== undefined && typeof patch.executionTiming === "string" && !TIMING.has(patch.executionTiming)) {
    errs.push({ field: "executionTiming", message: `must be one of: ${[...TIMING].join(", ")}` });
  }
  if (patch.externalModelUrl !== undefined && patch.externalModelUrl !== null && patch.externalModelUrl !== "") {
    const u = String(patch.externalModelUrl);
    if (!/^https?:\/\//i.test(u)) {
      errs.push({ field: "externalModelUrl", message: "must be an http(s) URL or empty" });
    }
  }
  return errs;
}

export async function getOrInitAgentConfig(): Promise<AgentConfigRow> {
  const rows = await db.select().from(agentConfigTable).limit(1);
  if (rows.length > 0) return rows[0];
  const [row] = await db.insert(agentConfigTable).values({}).returning();
  logger.info(
    { event: "config_init", id: row.id, timestamp: new Date().toISOString() },
    "agent-config: initialized with defaults",
  );
  return row;
}

const SECRET_KEYS = new Set(["coinbaseApiKey", "coinbaseApiSecret"]);

export function logConfigChange(
  before: AgentConfigRow | null,
  after: AgentConfigRow,
  source: string,
): void {
  const changes: Record<string, { from: unknown; to: unknown }> = {};
  if (!before) {
    changes["__init__"] = { from: null, to: "created" };
  } else {
    for (const key of Object.keys(after) as Array<keyof AgentConfigRow>) {
      if (key === "updatedAt" || key === "id") continue;
      const a = (before as Record<string, unknown>)[key as string];
      const b = (after as Record<string, unknown>)[key as string];
      if (JSON.stringify(a) !== JSON.stringify(b)) {
        if (SECRET_KEYS.has(key as string)) {
          changes[key as string] = { from: a ? "***" : null, to: b ? "***" : null };
        } else {
          changes[key as string] = { from: a, to: b };
        }
      }
    }
  }
  if (Object.keys(changes).length === 0) return;
  logger.info(
    { event: "config_change", source, timestamp: new Date().toISOString(), changes },
    "agent-config: updated",
  );
}

/**
 * Apply a validated patch to the persistent config row. Caller is responsible
 * for having run validateConfigPatch first; this function still clamps numeric
 * fields defensively. Logs the change with timestamp + source. Returns the
 * updated row.
 */
export async function applyConfigPatch(
  patch: Record<string, unknown>,
  source: string,
): Promise<AgentConfigRow> {
  const before = await getOrInitAgentConfig();
  const dbUpdates: Record<string, unknown> = {};

  if (typeof patch.strategy === "string" && STRATEGIES.has(patch.strategy)) dbUpdates.strategy = patch.strategy;
  if (typeof patch.riskTolerance === "string" && RISK.has(patch.riskTolerance)) dbUpdates.riskTolerance = patch.riskTolerance;
  if (typeof patch.rebalanceInterval === "string" && REBAL.has(patch.rebalanceInterval)) dbUpdates.rebalanceInterval = patch.rebalanceInterval;
  if (typeof patch.executionTiming === "string" && TIMING.has(patch.executionTiming)) dbUpdates.executionTiming = patch.executionTiming;
  if (patch.enabled !== undefined) dbUpdates.enabled = !!patch.enabled;
  if (patch.adaptiveTpSl !== undefined) dbUpdates.adaptiveTpSl = !!patch.adaptiveTpSl;
  if (patch.learningEnabled !== undefined) dbUpdates.learningEnabled = !!patch.learningEnabled;

  const numClamp = (k: string, col: string, lo: number, hi: number, isInt = false) => {
    if (patch[k] === undefined) return;
    const n = Number(patch[k]);
    if (!Number.isFinite(n)) return;
    dbUpdates[col] = clamp(isInt ? Math.floor(n) : n, lo, hi);
  };
  numClamp("stopLossPercent", "stopLossPercent", 0.1, 35);
  numClamp("takeProfitPercent", "takeProfitPercent", 0.1, 50);
  numClamp("maxPositionSize", "maxPositionSize", 0, 1_000_000);
  numClamp("maxConcurrentTrades", "maxConcurrentTrades", 1, 6, true);
  numClamp("learningAggressiveness", "learningAggressiveness", 0, 1);
  numClamp("minConfidenceToBuyLive", "minConfidenceToBuyLive", 0, 1);
  numClamp("minConfidenceToBuyPaper", "minConfidenceToBuyPaper", 0, 1);
  if (patch.autoConfigEnabled !== undefined) dbUpdates.autoConfigEnabled = !!patch.autoConfigEnabled;
  numClamp("autoConfigAggressiveness", "autoConfigAggressiveness", 0, 1);

  if (patch.assetRotationEnabled !== undefined) dbUpdates.assetRotationEnabled = !!patch.assetRotationEnabled;
  if (patch.assetRotationAutoSwap !== undefined) dbUpdates.assetRotationAutoSwap = !!patch.assetRotationAutoSwap;
  numClamp("assetRotationMaxActive", "assetRotationMaxActive", 1, 50, true);
  numClamp("assetRotationCoreSlots", "assetRotationCoreSlots", 1, 50, true);
  numClamp("assetRotationIntervalSec", "assetRotationIntervalSec", 10, 86400, true);
  numClamp("assetRotationDisableCooldownSec", "assetRotationDisableCooldownSec", 60, 86400, true);
  numClamp("assetRotationLossStreak", "assetRotationLossStreak", 1, 100, true);
  numClamp("assetRotationDrawdownPct", "assetRotationDrawdownPct", 0, 100);
  numClamp("assetRotationStickyBonus", "assetRotationStickyBonus", 0, 1);
  numClamp("assetRotationLookbackTrades", "assetRotationLookbackTrades", 1, 1000, true);

  if ("tradeSizePercent" in patch) {
    if (patch.tradeSizePercent === null || patch.tradeSizePercent === "" || patch.tradeSizePercent === undefined) {
      dbUpdates.tradeSizePercent = null;
    } else {
      const n = Number(patch.tradeSizePercent);
      dbUpdates.tradeSizePercent = Number.isFinite(n) && n > 0 ? Math.min(100, n) : null;
    }
  }
  if ("externalModelUrl" in patch) {
    dbUpdates.externalModelUrl = patch.externalModelUrl ? String(patch.externalModelUrl) : null;
  }
  if ("coinbaseApiKey" in patch) {
    dbUpdates.coinbaseApiKey = patch.coinbaseApiKey ? String(patch.coinbaseApiKey) : null;
  }
  if ("coinbaseApiSecret" in patch) {
    dbUpdates.coinbaseApiSecret = patch.coinbaseApiSecret ? String(patch.coinbaseApiSecret) : null;
  }

  if (Object.keys(dbUpdates).length === 0) return before;
  dbUpdates.updatedAt = new Date();

  const [after] = await db.update(agentConfigTable)
    .set(dbUpdates)
    .where(eq(agentConfigTable.id, before.id))
    .returning();

  logConfigChange(before, after, source);
  return after;
}

/**
 * Public response shape (masks secrets). Used by both /api/config and the
 * legacy /api/trading/config endpoints so the UI sees one consistent payload.
 */
export function serializeConfigForApi(c: AgentConfigRow): Record<string, unknown> {
  return {
    strategy: c.strategy,
    riskTolerance: c.riskTolerance,
    maxPositionSize: c.maxPositionSize,
    stopLossPercent: c.stopLossPercent,
    takeProfitPercent: c.takeProfitPercent,
    rebalanceInterval: c.rebalanceInterval,
    executionTiming: c.executionTiming,
    enabled: c.enabled,
    externalModelUrl: c.externalModelUrl ?? null,
    coinbaseApiKey: c.coinbaseApiKey
      ? `${c.coinbaseApiKey.slice(0, 8)}${"•".repeat(Math.max(0, c.coinbaseApiKey.length - 8))}`
      : null,
    coinbaseApiSecret: c.coinbaseApiSecret ? "•".repeat(24) : null,
    coinbaseConnected: !!(c.coinbaseApiKey && c.coinbaseApiSecret),
    maxConcurrentTrades: c.maxConcurrentTrades,
    tradeSizeUsd: c.tradeSizeUsd ?? null,
    tradeSizePercent: c.tradeSizePercent ?? null,
    adaptiveTpSl: !!c.adaptiveTpSl,
    learningEnabled: c.learningEnabled !== false,
    learningAggressiveness: c.learningAggressiveness ?? 0.5,
    minConfidenceToBuyLive: c.minConfidenceToBuyLive ?? 0,
    minConfidenceToBuyPaper: c.minConfidenceToBuyPaper ?? 0,
    autoConfigEnabled: !!c.autoConfigEnabled,
    autoConfigAggressiveness: c.autoConfigAggressiveness ?? 0.3,
    assetRotationEnabled: !!c.assetRotationEnabled,
    assetRotationAutoSwap: c.assetRotationAutoSwap !== false,
    assetRotationMaxActive: c.assetRotationMaxActive,
    assetRotationCoreSlots: c.assetRotationCoreSlots,
    assetRotationIntervalSec: c.assetRotationIntervalSec,
    assetRotationDisableCooldownSec: c.assetRotationDisableCooldownSec,
    assetRotationLossStreak: c.assetRotationLossStreak,
    assetRotationDrawdownPct: c.assetRotationDrawdownPct,
    assetRotationStickyBonus: c.assetRotationStickyBonus,
    assetRotationLookbackTrades: c.assetRotationLookbackTrades,
  };
}
