import { db, agentConfigTable, tradeOutcomesTable, parameterChangesTable } from "@workspace/db";
import { eq, desc, and, gte } from "drizzle-orm";
import { logger } from "./logger.js";
import { getOrInitAgentConfig, applyConfigPatch, type AgentConfigRow } from "./agent-config.js";
import { invalidateLearningFlags } from "./learning-control.js";

/**
 * Hard safety limits that ALL config sources (user, auto, default) must respect.
 * These are the absolute outer bounds — auto-config will never propose a value
 * outside this range, and the per-route validator clamps anything that slips
 * through. Override priority (highest wins):
 *
 *   1. SAFETY_LIMITS  (hard floors/ceilings — never violated)
 *   2. User overrides (fields listed in autoConfigUserOverrides — auto skips)
 *   3. Auto-config   (only writes to fields not in the user-override set)
 *   4. Defaults      (SAFE_BRAIN_DEFAULTS in agent-config.ts)
 */
export const SAFETY_LIMITS = {
  minConfidenceToBuyLive:  { min: 0,    max: 0.95 },
  minConfidenceToBuyPaper: { min: 0,    max: 0.95 },
  // Reserved for future tunables — keep the registry small and obvious.
} as const;

/** Subset of agent_config fields the auto-tuner is allowed to touch. */
export type AutoTunableField = keyof typeof SAFETY_LIMITS;

const TUNABLE_FIELDS: AutoTunableField[] = ["minConfidenceToBuyLive", "minConfidenceToBuyPaper"];

/**
 * How many recent CLOSED trades to evaluate when computing the "before" / "after"
 * performance baseline. Smaller = more responsive but noisier; larger = stable
 * but slow to react.
 */
const PERF_WINDOW = 30;

/** Minimum closed trades required before auto-config will propose anything. */
const MIN_SAMPLES = 10;

/** Cycle scheduler interval (ms). Aggressiveness scales the *step size*, NOT this. */
const SCHEDULE_INTERVAL_MS = 15 * 60 * 1000; // 15 minutes

/** N-trades trigger: every N closed trades, kick a cycle (per mode). */
const TRADES_PER_TRIGGER = 20;

/** Minimum expectancy improvement (relative) required to apply a change. */
const IMPROVEMENT_THRESHOLD = 0.05; // +5% expectancy

/** Maximum allowed *increase* in PnL standard deviation (relative). */
const STABILITY_TOLERANCE = 0.10; // up to +10% stddev permitted

export interface PerfMetrics {
  sampleCount: number;
  winRate: number;
  expectancy: number;
  avgPnlPct: number;
  stdPnlPct: number;
  maxDrawdownPct: number;
}

const ZERO_PERF: PerfMetrics = {
  sampleCount: 0, winRate: 0, expectancy: 0,
  avgPnlPct: 0, stdPnlPct: 0, maxDrawdownPct: 0,
};

export async function computeRecentPerf(mode: "paper" | "live", limit = PERF_WINDOW): Promise<PerfMetrics> {
  const rows = await db.select()
    .from(tradeOutcomesTable)
    .where(eq(tradeOutcomesTable.mode, mode))
    .orderBy(desc(tradeOutcomesTable.closedAt))
    .limit(limit);
  if (rows.length === 0) return { ...ZERO_PERF };
  const pcts = rows.map(r => r.pnlPercent);
  const wins = pcts.filter(p => p > 0).length;
  const winRate = wins / rows.length;
  const avgPnlPct = pcts.reduce((s, p) => s + p, 0) / rows.length;
  const winsArr = pcts.filter(p => p > 0);
  const lossArr = pcts.filter(p => p <= 0);
  const avgWin = winsArr.length ? winsArr.reduce((s, p) => s + p, 0) / winsArr.length : 0;
  const avgLoss = lossArr.length ? lossArr.reduce((s, p) => s + p, 0) / lossArr.length : 0;
  const expectancy = winRate * avgWin + (1 - winRate) * avgLoss;
  const variance = pcts.reduce((s, p) => s + (p - avgPnlPct) ** 2, 0) / rows.length;
  const stdPnlPct = Math.sqrt(variance);
  // Drawdown over the chronological sequence (we fetched DESC so reverse).
  let peak = 0, runningPnl = 0, maxDD = 0;
  for (let i = rows.length - 1; i >= 0; i--) {
    runningPnl += pcts[i];
    if (runningPnl > peak) peak = runningPnl;
    const dd = peak - runningPnl;
    if (dd > maxDD) maxDD = dd;
  }
  return {
    sampleCount: rows.length,
    winRate, expectancy, avgPnlPct, stdPnlPct,
    maxDrawdownPct: maxDD,
  };
}

interface Proposal {
  field: AutoTunableField;
  oldValue: number;
  newValue: number;
  reason: string;
  confidence: number;
}

/**
 * Propose adjustments to the confidence-to-buy threshold based on recent
 * performance. The single, well-understood signal:
 *   - Win rate < 35% & enough samples → raise threshold (be picker)
 *   - Win rate > 60% & sample count low → lower threshold slightly (more trades)
 * Step size scales with `aggressiveness` (0..1).
 */
function proposeForMode(
  mode: "paper" | "live",
  perf: PerfMetrics,
  current: number,
  aggressiveness: number,
): Proposal | null {
  if (perf.sampleCount < MIN_SAMPLES) return null;
  const field = (mode === "live" ? "minConfidenceToBuyLive" : "minConfidenceToBuyPaper") as AutoTunableField;
  const limits = SAFETY_LIMITS[field];
  const baseStep = 0.05;
  const step = baseStep * (0.5 + aggressiveness); // 0.025 .. 0.075
  let proposed: number | null = null;
  let reason = "";
  let confidence = 0;
  if (perf.winRate < 0.35 && perf.expectancy <= 0) {
    proposed = Math.min(current + step, limits.max);
    reason = `recent winRate ${(perf.winRate * 100).toFixed(0)}% / expectancy ${perf.expectancy.toFixed(2)}% — raise confidence floor to be more selective`;
    confidence = clamp(0.5 + (0.35 - perf.winRate) * 1.5, 0, 1);
  } else if (perf.winRate > 0.60 && perf.expectancy > 0 && current > limits.min) {
    proposed = Math.max(current - step, limits.min);
    reason = `recent winRate ${(perf.winRate * 100).toFixed(0)}% / expectancy +${perf.expectancy.toFixed(2)}% — relax confidence floor to capture more trades`;
    confidence = clamp(0.5 + (perf.winRate - 0.60) * 1.5, 0, 1);
  }
  if (proposed === null || Math.abs(proposed - current) < 1e-6) return null;
  return { field, oldValue: current, newValue: proposed, reason, confidence };
}

const clamp = (n: number, lo: number, hi: number) => Math.min(Math.max(n, lo), hi);

/** Persist the proposal as a parameterChanges row. Returns the inserted id. */
async function recordChange(
  proposal: Proposal,
  mode: "paper" | "live",
  applied: boolean,
  perfBefore: PerfMetrics,
  rejectedReason: string | null,
): Promise<number> {
  const [row] = await db.insert(parameterChangesTable).values({
    scope: "auto-config",
    paramKey: `${mode}:${proposal.field}`,
    oldValue: proposal.oldValue,
    newValue: proposal.newValue,
    reason: proposal.reason,
    source: "auto",
    status: applied ? "applied" : "rejected",
    metadata: {
      mode,
      confidence: proposal.confidence,
      perfBefore,
      rejectedReason,
    },
  }).returning({ id: parameterChangesTable.id });
  return row.id;
}

/**
 * Re-evaluate the most recent applied change for this mode. If recent
 * performance regressed by more than IMPROVEMENT_THRESHOLD vs the captured
 * perfBefore, revert the change automatically. This is how we satisfy the
 * "improvement > threshold" + "stability not reduced" gate post-hoc — we let
 * the change run for one cycle and then judge it on real outcomes.
 */
async function maybeRollbackLastApplied(mode: "paper" | "live", currentPerf: PerfMetrics): Promise<void> {
  const recent = await db.select()
    .from(parameterChangesTable)
    .where(and(
      eq(parameterChangesTable.scope, "auto-config"),
      eq(parameterChangesTable.status, "applied"),
    ))
    .orderBy(desc(parameterChangesTable.createdAt))
    .limit(10);
  // Find the most recent applied change for this mode.
  const last = recent.find(r => {
    const meta = r.metadata as { mode?: string };
    return meta?.mode === mode;
  });
  if (!last) return;
  // Need enough fresh trades since the change to fairly judge it.
  const since = last.createdAt;
  const freshCount = await db.select()
    .from(tradeOutcomesTable)
    .where(and(eq(tradeOutcomesTable.mode, mode), gte(tradeOutcomesTable.closedAt, since)))
    .limit(MIN_SAMPLES);
  if (freshCount.length < MIN_SAMPLES) return;
  const meta = (last.metadata as { perfBefore?: PerfMetrics }) ?? {};
  const before = meta.perfBefore ?? ZERO_PERF;
  // Apply gate: expectancy must have IMPROVED by IMPROVEMENT_THRESHOLD AND
  // stddev must NOT have increased by more than STABILITY_TOLERANCE.
  const expImproved = currentPerf.expectancy > before.expectancy * (1 + IMPROVEMENT_THRESHOLD)
    || (before.expectancy <= 0 && currentPerf.expectancy > before.expectancy + 0.1);
  const stableEnough = before.stdPnlPct === 0
    ? true
    : currentPerf.stdPnlPct <= before.stdPnlPct * (1 + STABILITY_TOLERANCE);
  if (expImproved && stableEnough) return; // change validated, leave it

  // Roll back: restore old value.
  const fieldKey = (last.paramKey as string).split(":")[1] as AutoTunableField;
  if (!TUNABLE_FIELDS.includes(fieldKey)) return;
  const oldVal = Number(last.oldValue);
  if (!Number.isFinite(oldVal)) return;
  await applyConfigPatch({ [fieldKey]: oldVal }, "auto-config:rollback");
  await db.update(parameterChangesTable)
    .set({
      status: "reverted",
      revertedAt: new Date(),
      metadata: { ...(meta as Record<string, unknown>), perfAfter: currentPerf, revertReason: !expImproved ? "no-improvement" : "stability-degraded" },
    })
    .where(eq(parameterChangesTable.id, last.id));
  logger.info({
    event: "auto_config_rollback", mode, field: fieldKey,
    from: last.newValue, to: oldVal,
    expectancyBefore: before.expectancy, expectancyAfter: currentPerf.expectancy,
    stdBefore: before.stdPnlPct, stdAfter: currentPerf.stdPnlPct,
  }, "auto-config: rolled back unsuccessful change");
}

export interface AutoConfigCycleResult {
  mode: "paper" | "live";
  ranAt: string;
  skipped?: string;
  perfBefore: PerfMetrics;
  proposals: Array<{ field: string; oldValue: number; newValue: number; applied: boolean; reason: string; rejectedReason?: string; confidence: number }>;
}

/**
 * Run a single auto-config cycle for the given mode. Idempotent.
 * Honors source priority: hard safety > user overrides > auto > defaults.
 */
export async function runAutoConfigCycle(mode: "paper" | "live"): Promise<AutoConfigCycleResult> {
  const ranAt = new Date().toISOString();
  const cfg = await getOrInitAgentConfig();
  const result: AutoConfigCycleResult = { mode, ranAt, perfBefore: { ...ZERO_PERF }, proposals: [] };

  if (!cfg.autoConfigEnabled) {
    return { ...result, skipped: "auto-config disabled" };
  }

  const perf = await computeRecentPerf(mode);
  result.perfBefore = perf;
  if (perf.sampleCount < MIN_SAMPLES) {
    return { ...result, skipped: `insufficient samples (${perf.sampleCount}/${MIN_SAMPLES})` };
  }

  // 1. Validate previous applied change (rollback if it didn't help).
  await maybeRollbackLastApplied(mode, perf);

  // 2. Refresh config (rollback may have mutated it) and propose new changes.
  const cfgAfterRollback = await getOrInitAgentConfig();
  const userOverrides = new Set(cfgAfterRollback.autoConfigUserOverrides ?? []);
  const aggressiveness = clamp(Number(cfgAfterRollback.autoConfigAggressiveness ?? 0.3), 0, 1);
  const currentField = mode === "live" ? cfgAfterRollback.minConfidenceToBuyLive : cfgAfterRollback.minConfidenceToBuyPaper;
  const fieldName = mode === "live" ? "minConfidenceToBuyLive" : "minConfidenceToBuyPaper";

  if (userOverrides.has(fieldName)) {
    result.proposals.push({
      field: fieldName, oldValue: currentField, newValue: currentField,
      applied: false, rejectedReason: "user override active — auto-config skips",
      reason: "skipped", confidence: 0,
    });
  } else {
    const proposal = proposeForMode(mode, perf, currentField ?? 0, aggressiveness);
    if (proposal) {
      // Hard safety clamp (defense in depth).
      const limits = SAFETY_LIMITS[proposal.field];
      proposal.newValue = clamp(proposal.newValue, limits.min, limits.max);
      // Apply optimistically; the next cycle judges it via maybeRollbackLastApplied.
      try {
        await applyConfigPatch({ [proposal.field]: proposal.newValue }, "auto-config");
        await recordChange(proposal, mode, true, perf, null);
        result.proposals.push({ field: proposal.field, oldValue: proposal.oldValue, newValue: proposal.newValue, applied: true, reason: proposal.reason, confidence: proposal.confidence });
        logger.info({ event: "auto_config_apply", mode, field: proposal.field, from: proposal.oldValue, to: proposal.newValue, confidence: proposal.confidence, reason: proposal.reason, perf }, "auto-config: applied proposal");
      } catch (err) {
        const msg = err instanceof Error ? err.message : String(err);
        await recordChange(proposal, mode, false, perf, msg);
        result.proposals.push({ field: proposal.field, oldValue: proposal.oldValue, newValue: proposal.newValue, applied: false, rejectedReason: msg, reason: proposal.reason, confidence: proposal.confidence });
      }
    }
  }

  // Stamp lastRunAt regardless of whether anything changed.
  await db.update(agentConfigTable)
    .set({ autoConfigLastRunAt: new Date() })
    .where(eq(agentConfigTable.id, cfg.id));
  invalidateLearningFlags();
  return result;
}

// ── Trigger plumbing ────────────────────────────────────────────────────────

let scheduleTimer: NodeJS.Timeout | null = null;
const tradesSinceCycle: Record<"paper" | "live", number> = { paper: 0, live: 0 };
let lastSchedulerError: string | null = null;
let lastSchedulerRunAt: string | null = null;

/** Called from risk-monitor's close-trade hook (and any other close site). */
export function notifyTradeClosed(mode: "paper" | "live"): void {
  tradesSinceCycle[mode]++;
  if (tradesSinceCycle[mode] >= TRADES_PER_TRIGGER) {
    tradesSinceCycle[mode] = 0;
    void runAutoConfigCycle(mode).catch(err => {
      logger.warn({ err: err instanceof Error ? err.message : String(err), mode }, "auto-config: trade-trigger cycle failed");
    });
  }
}

export function startAutoConfigScheduler(): void {
  if (scheduleTimer) return;
  scheduleTimer = setInterval(async () => {
    lastSchedulerRunAt = new Date().toISOString();
    try {
      await runAutoConfigCycle("paper");
      await runAutoConfigCycle("live");
      lastSchedulerError = null;
    } catch (err) {
      lastSchedulerError = err instanceof Error ? err.message : String(err);
      logger.warn({ err: lastSchedulerError }, "auto-config: scheduled cycle failed");
    }
  }, SCHEDULE_INTERVAL_MS);
  // Allow the process to exit even if this timer is still scheduled.
  scheduleTimer.unref?.();
  logger.info({ intervalMs: SCHEDULE_INTERVAL_MS }, "auto-config: scheduler started");
}

export function getAutoConfigStatus() {
  return {
    schedulerRunning: !!scheduleTimer,
    intervalMs: SCHEDULE_INTERVAL_MS,
    tradesPerTrigger: TRADES_PER_TRIGGER,
    lastSchedulerRunAt,
    lastSchedulerError,
    pendingTrades: { ...tradesSinceCycle },
    safetyLimits: SAFETY_LIMITS,
    tunableFields: TUNABLE_FIELDS,
    minSamples: MIN_SAMPLES,
    improvementThreshold: IMPROVEMENT_THRESHOLD,
    stabilityTolerance: STABILITY_TOLERANCE,
  };
}

export async function getAutoConfigHistory(limit = 50): Promise<Array<{
  id: number; mode: string; field: string; oldValue: number; newValue: number;
  reason: string; status: string; confidence: number;
  perfBefore: PerfMetrics | null; perfAfter: PerfMetrics | null;
  createdAt: string; revertedAt: string | null;
}>> {
  const rows = await db.select()
    .from(parameterChangesTable)
    .where(eq(parameterChangesTable.scope, "auto-config"))
    .orderBy(desc(parameterChangesTable.createdAt))
    .limit(Math.max(1, Math.min(200, limit)));
  return rows.map(r => {
    const meta = (r.metadata ?? {}) as { mode?: string; confidence?: number; perfBefore?: PerfMetrics; perfAfter?: PerfMetrics };
    const [modePart, fieldPart] = (r.paramKey as string).split(":");
    return {
      id: r.id,
      mode: meta.mode ?? modePart,
      field: fieldPart,
      oldValue: Number(r.oldValue),
      newValue: Number(r.newValue),
      reason: r.reason,
      status: r.status,
      confidence: meta.confidence ?? 0,
      perfBefore: meta.perfBefore ?? null,
      perfAfter: meta.perfAfter ?? null,
      createdAt: r.createdAt.toISOString(),
      revertedAt: r.revertedAt ? r.revertedAt.toISOString() : null,
    };
  });
}

/**
 * Mark fields as user-overridden. Auto-config will refuse to touch them
 * until they're cleared. Called from POST /api/config when source != "auto".
 */
export async function markUserOverrides(fields: string[]): Promise<void> {
  if (fields.length === 0) return;
  // Only fields in our tunable registry are meaningful — silently ignore the rest.
  const filtered = fields.filter(f => TUNABLE_FIELDS.includes(f as AutoTunableField));
  if (filtered.length === 0) return;
  const cfg = await getOrInitAgentConfig();
  const existing = new Set(cfg.autoConfigUserOverrides ?? []);
  let mutated = false;
  for (const f of filtered) {
    if (!existing.has(f)) { existing.add(f); mutated = true; }
  }
  if (!mutated) return;
  await db.update(agentConfigTable)
    .set({ autoConfigUserOverrides: [...existing] })
    .where(eq(agentConfigTable.id, cfg.id));
  logger.info({ event: "auto_config_user_override_added", fields: filtered, allOverrides: [...existing] }, "auto-config: user override recorded");
}

export async function clearUserOverrides(fields?: string[]): Promise<string[]> {
  const cfg = await getOrInitAgentConfig();
  const existing = new Set(cfg.autoConfigUserOverrides ?? []);
  if (!fields || fields.length === 0) {
    if (existing.size === 0) return [];
    await db.update(agentConfigTable)
      .set({ autoConfigUserOverrides: [] })
      .where(eq(agentConfigTable.id, cfg.id));
    logger.info({ event: "auto_config_user_override_cleared", cleared: [...existing] }, "auto-config: all user overrides cleared");
    return [...existing];
  }
  const cleared: string[] = [];
  for (const f of fields) {
    if (existing.delete(f)) cleared.push(f);
  }
  if (cleared.length === 0) return [];
  await db.update(agentConfigTable)
    .set({ autoConfigUserOverrides: [...existing] })
    .where(eq(agentConfigTable.id, cfg.id));
  logger.info({ event: "auto_config_user_override_cleared", cleared }, "auto-config: user overrides cleared");
  return cleared;
}
