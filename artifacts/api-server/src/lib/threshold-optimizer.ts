import { db, tradesTable, agentConfigTable } from "@workspace/db";
import { and, desc, eq } from "drizzle-orm";
import { isLearningEnabled, getLearningAggressiveness, recordParamChange } from "./learning-control.js";
import { getOverride } from "./parameter-overrides.js";
import { logger } from "./logger.js";

const LOOKBACK_TRADES = 200;
const MIN_SAMPLES = 30;
const CANDIDATES = [0, 0.3, 0.4, 0.5, 0.6, 0.7];
const MAX_STEP = 0.05;          // confidence units per cycle, before aggressiveness scaling
const RECOMPUTE_INTERVAL_MS = 60_000; // throttle DB work

interface ClosedPair { confidence: number; pnlPct: number }
const lastRunByMode: Record<string, number> = {};

async function fetchClosedTrades(mode: "live" | "paper"): Promise<ClosedPair[]> {
  // Pair each SELL with the most recent BUY before it for the same symbol; use BUY's confidence + SELL's pnl%.
  const rows = await db.select().from(tradesTable)
    .where(and(eq(tradesTable.mode, mode), eq(tradesTable.action, "SELL")))
    .orderBy(desc(tradesTable.timestamp))
    .limit(LOOKBACK_TRADES);

  const out: ClosedPair[] = [];
  for (const sell of rows) {
    if (sell.pnl == null) continue;
    const [buy] = await db.select().from(tradesTable)
      .where(and(eq(tradesTable.mode, mode), eq(tradesTable.symbol, sell.symbol), eq(tradesTable.action, "BUY")))
      .orderBy(desc(tradesTable.timestamp))
      .limit(1);
    if (!buy) continue;
    if (buy.timestamp.getTime() > sell.timestamp.getTime()) continue;
    const cost = buy.price * buy.quantity;
    if (cost <= 0) continue;
    const pnlPct = (sell.pnl / cost) * 100;
    out.push({ confidence: buy.confidence, pnlPct });
  }
  return out;
}

interface Candidate { threshold: number; trades: number; winRate: number; avgWin: number; avgLoss: number; expectancy: number }

function gridSearch(samples: ClosedPair[]): Candidate[] {
  return CANDIDATES.map(threshold => {
    const subset = samples.filter(s => s.confidence >= threshold);
    if (subset.length === 0) {
      return { threshold, trades: 0, winRate: 0, avgWin: 0, avgLoss: 0, expectancy: 0 };
    }
    const wins = subset.filter(s => s.pnlPct > 0);
    const losses = subset.filter(s => s.pnlPct < 0);
    const winRate = wins.length / subset.length;
    const avgWin = wins.length ? wins.reduce((a, s) => a + s.pnlPct, 0) / wins.length : 0;
    const avgLoss = losses.length ? losses.reduce((a, s) => a + s.pnlPct, 0) / losses.length : 0;
    const expectancy = (winRate * avgWin) + ((1 - winRate) * avgLoss);
    return { threshold, trades: subset.length, winRate, avgWin, avgLoss, expectancy };
  });
}

export interface ThresholdAnalysis {
  mode: "live" | "paper";
  samples: number;
  current: number;
  recommended: number | null;
  candidates: Candidate[];
  applied: boolean;
  newValue?: number;
  reason: string;
}

/** Run the optimizer for one mode. Returns analysis + whether a change was applied. */
export async function recomputeConfidenceThreshold(mode: "live" | "paper", opts: { dryRun?: boolean } = {}): Promise<ThresholdAnalysis> {
  const dryRun = !!opts.dryRun;
  const samples = await fetchClosedTrades(mode);
  const cfgRows = await db.select().from(agentConfigTable).limit(1);
  const cfg = cfgRows[0];
  const currentField = mode === "live" ? "minConfidenceToBuyLive" : "minConfidenceToBuyPaper";
  const current = (cfg?.[currentField] ?? 0) as number;

  const candidates = gridSearch(samples);
  if (samples.length < MIN_SAMPLES) {
    return { mode, samples: samples.length, current, recommended: null, candidates, applied: false, reason: `Need ≥${MIN_SAMPLES} closed trades (have ${samples.length})` };
  }
  // Best candidate by expectancy, with tie-break on more trades (higher statistical confidence).
  const eligible = candidates.filter(c => c.trades >= 10);
  if (eligible.length === 0) {
    return { mode, samples: samples.length, current, recommended: null, candidates, applied: false, reason: "No threshold has ≥10 trades" };
  }
  eligible.sort((a, b) => b.expectancy - a.expectancy || b.trades - a.trades);
  const best = eligible[0];

  // Don't move at all if the current is already at the optimum.
  if (Math.abs(current - best.threshold) < 0.005) {
    return { mode, samples: samples.length, current, recommended: best.threshold, candidates, applied: false, reason: "Already at optimum" };
  }

  // Master switch
  if (!(await isLearningEnabled())) {
    return { mode, samples: samples.length, current, recommended: best.threshold, candidates, applied: false, reason: "Learning disabled by master switch" };
  }
  // Manual override pinned?
  const override = await getOverride("threshold-optimizer", `minConfidenceToBuy:${mode}`);
  if (override) {
    return { mode, samples: samples.length, current, recommended: best.threshold, candidates, applied: false, reason: `Pinned by manual override${override.pinnedUntil ? ` until ${override.pinnedUntil.toISOString()}` : ""}` };
  }

  // Smooth toward target by aggressiveness * (target - current), clamped by MAX_STEP.
  const aggr = await getLearningAggressiveness();
  const rawDelta = (best.threshold - current) * aggr;
  const delta = Math.max(-MAX_STEP, Math.min(MAX_STEP, rawDelta));
  const newValue = Math.max(0, Math.min(1, Math.round((current + delta) * 100) / 100));

  if (Math.abs(newValue - current) < 0.005) {
    return { mode, samples: samples.length, current, recommended: best.threshold, candidates, applied: false, reason: "Step too small to apply (within rounding)" };
  }

  if (dryRun) {
    return { mode, samples: samples.length, current, recommended: best.threshold, candidates, applied: false, newValue, reason: "Dry run — would apply" };
  }
  await db.update(agentConfigTable).set({ [currentField]: newValue, updatedAt: new Date() }).where(eq(agentConfigTable.id, cfg!.id));
  await recordParamChange({
    scope: "threshold-optimizer",
    paramKey: `minConfidenceToBuy:${mode}`,
    oldValue: { threshold: current },
    newValue: { threshold: newValue },
    reason: `Optimum ${best.threshold.toFixed(2)} (n=${best.trades}, expectancy ${best.expectancy.toFixed(3)}%) — stepped from ${current.toFixed(2)} by ${(delta).toFixed(3)} (aggr ${aggr.toFixed(2)})`,
    metadata: { mode, target: best.threshold, samples: samples.length, candidates },
  });

  logger.info({ mode, current, newValue, target: best.threshold, samples: samples.length }, "Confidence threshold updated");
  return { mode, samples: samples.length, current, recommended: best.threshold, candidates, applied: true, newValue, reason: "Applied" };
}

/** Throttled background recompute called from BUY/SELL hot paths. Best-effort; never throws. */
export function scheduleThresholdRecompute(mode: "live" | "paper"): void {
  const now = Date.now();
  if ((lastRunByMode[mode] ?? 0) > now - RECOMPUTE_INTERVAL_MS) return;
  lastRunByMode[mode] = now;
  void recomputeConfidenceThreshold(mode).catch(err =>
    logger.warn({ err, mode }, "Threshold recompute failed"));
}

export function getThresholdOptimizerStatus() {
  return {
    lastRunByMode: { ...lastRunByMode },
    intervalMs: RECOMPUTE_INTERVAL_MS,
  };
}

export async function getCurrentThreshold(mode: "live" | "paper"): Promise<number> {
  const cfg = (await db.select().from(agentConfigTable).limit(1))[0];
  const v = mode === "live" ? cfg?.minConfidenceToBuyLive : cfg?.minConfidenceToBuyPaper;
  return v ?? 0;
}
