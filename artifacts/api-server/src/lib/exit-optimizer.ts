import { db, tradeOutcomesTable } from "@workspace/db";
import { desc } from "drizzle-orm";
import { adaptiveTpSlForGrade } from "./adaptive-tp-sl.js";
import { getCloseCounter } from "./exit-outcomes.js";
import { isLearningEnabled, recordParamChange } from "./learning-control.js";
import { getOverride } from "./parameter-overrides.js";
import { logger } from "./logger.js";

const MIN_SAMPLES = 20;
const RECOMPUTE_EVERY_N_CLOSES = 25;
const LOOKBACK_LIMIT = 500;

// Walk-forward + stability constants
const HOLDOUT_FRAC = 0.30;        // newest 30% used for validation
const MAX_STEP_PCT = 0.10;        // cap parameter change at ±10% per update
const EMA_ALPHA = 0.30;           // weight given to new candidate; 0.7 to previous
const REVERT_MARGIN = 0.05;       // candidate must beat baseline by ≥ this much (% expectancy) on holdout

// Per-bucket grid (TP × SL combinations to evaluate)
const TP_GRID = [0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0, 2.25, 2.5, 3.0];
const SL_GRID = [0.4, 0.5, 0.7, 0.85, 1.0, 1.25, 1.5, 2.0];

export interface BucketStats {
  key: string;            // "<grade>|<regime>"
  grade: string;
  regime: string;
  count: number;
  // realised stats
  avgMfe: number;
  p70Mfe: number;
  p80Mfe: number;
  avgMae: number;
  p80Mae: number;
  p90Mae: number;
  winRate: number;
  expectancy: number;     // realised: (winRate*avgWin) + ((1-winRate)*avgLoss)
  // applied (post-EMA, post-cap)
  tp: number;
  sl: number;
  source: "learned" | "fallback";
  // calibration trace (for UI)
  candidateTp: number | null;       // raw grid-search winner on full set
  candidateSl: number | null;
  candidateExpectancy: number | null;
  holdoutExpectancy: number | null; // expectancy of candidate on newest HOLDOUT_FRAC
  holdoutBaseline: number | null;   // realised expectancy on the same holdout
  previousTp: number | null;        // value applied before this rebuild
  previousSl: number | null;
  deltaTpPct: number | null;        // (tp - previousTp) / previousTp
  deltaSlPct: number | null;
  reverted: boolean;                // true if walk-forward rejected the candidate
  confidence: number;               // 0..1 — sample-size + holdout-improvement weighted
}

let cache: Map<string, BucketStats> | null = null;
let cacheBuiltAtCounter = -1;

// Persisted across rebuilds (in-memory) so EMA + cap + revert have memory.
const previousApplied = new Map<string, { tp: number; sl: number; holdoutExpectancy: number | null }>();

function percentile(sortedAsc: number[], p: number): number {
  if (sortedAsc.length === 0) return 0;
  const idx = Math.min(sortedAsc.length - 1, Math.max(0, Math.floor(p * (sortedAsc.length - 1))));
  return sortedAsc[idx];
}

function bucketKey(grade: string | null, regime: string | null): string {
  return `${grade ?? "none"}|${regime ?? "unknown"}`;
}

interface OutcomeRow {
  pnlPercent: number;
  mfePercent: number;
  maePercent: number;
  pnl: number;
}

/** Replay a single TP/SL combo against a set of trades using MFE/MAE as proxy. */
function expectancyForCombo(rows: OutcomeRow[], tp: number, sl: number): { expectancy: number; winRate: number } {
  if (rows.length === 0) return { expectancy: 0, winRate: 0 };
  let wins = 0; let losses = 0; let sumWin = 0; let sumLoss = 0;
  for (const r of rows) {
    const wouldStop = r.maePercent <= -sl;
    const wouldTp = r.mfePercent >= tp;
    let outPct: number;
    if (wouldStop) outPct = -sl;        // worst-case ordering: stop fires first
    else if (wouldTp) outPct = tp;
    else outPct = r.pnlPercent;
    if (outPct > 0) { wins++; sumWin += outPct; }
    else if (outPct < 0) { losses++; sumLoss += outPct; }
  }
  const winRate = wins / rows.length;
  const avgWin = wins > 0 ? sumWin / wins : 0;
  const avgLoss = losses > 0 ? sumLoss / losses : 0;
  return { expectancy: (winRate * avgWin) + ((1 - winRate) * avgLoss), winRate };
}

/** Realised expectancy (no override) on a row set. */
function realisedExpectancy(rows: OutcomeRow[]): number {
  if (rows.length === 0) return 0;
  const wins = rows.filter(r => r.pnl > 0);
  const losses = rows.filter(r => r.pnl < 0);
  const wr = wins.length / rows.length;
  const aw = wins.length > 0 ? wins.reduce((s, r) => s + r.pnlPercent, 0) / wins.length : 0;
  const al = losses.length > 0 ? losses.reduce((s, r) => s + r.pnlPercent, 0) / losses.length : 0;
  return (wr * aw) + ((1 - wr) * al);
}

/** Grid-search TP×SL on `rows` and return the combo with the highest expectancy. */
function gridSearch(rows: OutcomeRow[]): { tp: number; sl: number; expectancy: number } {
  let best = { tp: TP_GRID[0], sl: SL_GRID[0], expectancy: -Infinity };
  for (const tp of TP_GRID) {
    for (const sl of SL_GRID) {
      const { expectancy } = expectancyForCombo(rows, tp, sl);
      if (expectancy > best.expectancy) best = { tp, sl, expectancy };
    }
  }
  return best;
}

/** Apply step cap (±MAX_STEP_PCT) and EMA smoothing relative to a previous value. */
function smoothAndCap(prev: number | null, candidate: number): number {
  if (prev === null || prev <= 0) return candidate;
  const ema = (1 - EMA_ALPHA) * prev + EMA_ALPHA * candidate;
  const maxUp = prev * (1 + MAX_STEP_PCT);
  const maxDown = prev * (1 - MAX_STEP_PCT);
  return Math.max(maxDown, Math.min(maxUp, ema));
}

async function rebuildCache(): Promise<Map<string, BucketStats>> {
  // Outcomes are stored newest-first (desc). For walk-forward we treat the
  // first HOLDOUT_FRAC of the array as the *newest* holdout, and the rest as
  // the older training window.
  const rows = await db.select().from(tradeOutcomesTable)
    .orderBy(desc(tradeOutcomesTable.closedAt))
    .limit(LOOKBACK_LIMIT);

  const groups = new Map<string, typeof rows>();
  for (const r of rows) {
    const k = bucketKey(r.tradeGrade, r.regime);
    const arr = groups.get(k) ?? [];
    arr.push(r);
    groups.set(k, arr);
  }

  const out = new Map<string, BucketStats>();
  for (const [k, arr] of groups.entries()) {
    const grade = arr[0].tradeGrade ?? "none";
    const regime = arr[0].regime ?? "unknown";

    // Distribution stats (informational; UI shows these too)
    const mfes = arr.map(r => r.mfePercent).sort((a, b) => a - b);
    const maesAbs = arr.map(r => Math.abs(r.maePercent)).sort((a, b) => a - b);
    const wins = arr.filter(r => r.pnl > 0);
    const losses = arr.filter(r => r.pnl < 0);
    const winRate = arr.length > 0 ? wins.length / arr.length : 0;
    const avgWin = wins.length > 0 ? wins.reduce((s, r) => s + r.pnlPercent, 0) / wins.length : 0;
    const avgLoss = losses.length > 0 ? losses.reduce((s, r) => s + r.pnlPercent, 0) / losses.length : 0;
    const realisedExp = (winRate * avgWin) + ((1 - winRate) * avgLoss);

    const avgMfe = mfes.reduce((s, v) => s + v, 0) / mfes.length;
    const avgMae = -(maesAbs.reduce((s, v) => s + v, 0) / maesAbs.length);
    const p70Mfe = percentile(mfes, 0.70);
    const p80Mfe = percentile(mfes, 0.80);
    const p80Mae = percentile(maesAbs, 0.80);
    const p90Mae = percentile(maesAbs, 0.90);

    const prev = previousApplied.get(k) ?? null;
    let tpApplied: number;
    let slApplied: number;
    let source: "learned" | "fallback";
    let candidateTp: number | null = null;
    let candidateSl: number | null = null;
    let candidateExp: number | null = null;
    let holdoutExp: number | null = null;
    let holdoutBaseline: number | null = null;
    let reverted = false;
    let confidence = 0;

    // Strict walk-forward: split into older training window + newest HOLDOUT_FRAC.
    // The candidate is selected from the training split ONLY; the holdout is
    // never seen during selection. Both train and holdout must individually
    // meet MIN_SAMPLES, otherwise we fall back to the grade table.
    const holdoutSize = Math.max(5, Math.floor(arr.length * HOLDOUT_FRAC));
    const holdout = arr.slice(0, holdoutSize);          // newest
    const train = arr.slice(holdoutSize);               // older
    if (train.length >= MIN_SAMPLES && holdout.length >= 5) {
      const trainBest = gridSearch(train);
      // The "candidate" displayed in the UI is exactly the params we would
      // apply if the holdout test passes — i.e. the train-only winner.
      candidateTp = trainBest.tp;
      candidateSl = trainBest.sl;
      candidateExp = Math.round(trainBest.expectancy * 1000) / 1000;

      const holdoutCombo = expectancyForCombo(holdout, trainBest.tp, trainBest.sl);
      holdoutExp = Math.round(holdoutCombo.expectancy * 1000) / 1000;
      holdoutBaseline = Math.round(realisedExpectancy(holdout) * 1000) / 1000;

      // Strict revert criterion (spec §8/9): must beat holdout baseline by
      // REVERT_MARGIN regardless of whether a prior applied value exists.
      const beatsBaseline = holdoutExp >= holdoutBaseline + REVERT_MARGIN;
      if (beatsBaseline) {
        tpApplied = smoothAndCap(prev?.tp ?? null, trainBest.tp);
        slApplied = smoothAndCap(prev?.sl ?? null, trainBest.sl);
        source = "learned";
      } else if (prev) {
        // Keep previously applied values (revert).
        tpApplied = prev.tp;
        slApplied = prev.sl;
        reverted = true;
        source = "learned";
      } else {
        // No prior + candidate failed walk-forward → fallback table.
        const fb = adaptiveTpSlForGrade(grade as "A+" | "A" | "B" | "C" | null);
        tpApplied = fb?.tpPercent ?? 1.0;
        slApplied = fb?.slPercent ?? 0.8;
        source = "fallback";
        reverted = true;
      }

      // Confidence: sample-size weight × holdout-edge weight (clamped 0..1).
      const sampleWeight = Math.min(1, arr.length / 100);
      const edge = Math.max(0, holdoutExp - holdoutBaseline);
      const edgeWeight = Math.min(1, edge / 0.5);
      confidence = Math.round(sampleWeight * (0.5 + 0.5 * edgeWeight) * 100) / 100;
    } else {
      const fb = adaptiveTpSlForGrade(grade as "A+" | "A" | "B" | "C" | null);
      tpApplied = fb?.tpPercent ?? 1.0;
      slApplied = fb?.slPercent ?? 0.8;
      source = "fallback";
      confidence = 0;
    }

    // Round and persist applied for next rebuild.
    tpApplied = Math.max(0.3, Math.round(tpApplied * 100) / 100);
    slApplied = Math.max(0.3, Math.round(slApplied * 100) / 100);
    if (source === "learned") {
      previousApplied.set(k, { tp: tpApplied, sl: slApplied, holdoutExpectancy: holdoutExp });
    }

    const previousTp = prev?.tp ?? null;
    const previousSl = prev?.sl ?? null;
    const deltaTpPct = previousTp ? Math.round(((tpApplied - previousTp) / previousTp) * 1000) / 1000 : null;
    const deltaSlPct = previousSl ? Math.round(((slApplied - previousSl) / previousSl) * 1000) / 1000 : null;

    out.set(k, {
      key: k, grade, regime, count: arr.length,
      avgMfe, p70Mfe, p80Mfe, avgMae, p80Mae: -p80Mae, p90Mae: -p90Mae,
      winRate, expectancy: Math.round(realisedExp * 1000) / 1000,
      tp: tpApplied, sl: slApplied, source,
      candidateTp, candidateSl, candidateExpectancy: candidateExp,
      holdoutExpectancy: holdoutExp, holdoutBaseline,
      previousTp, previousSl, deltaTpPct, deltaSlPct,
      reverted, confidence,
    });
  }
  return out;
}

async function ensureCache(): Promise<Map<string, BucketStats>> {
  const cur = getCloseCounter();
  const stale = cache === null || (cur - cacheBuiltAtCounter) >= RECOMPUTE_EVERY_N_CLOSES;
  if (stale) {
    try {
      const prev = cache;
      const next = await rebuildCache();
      // Audit-log bucket changes (TP/SL moves ≥0.05%, learned↔fallback transitions, removals, reverts).
      if (prev) {
        for (const [k, nv] of next.entries()) {
          const old = prev.get(k);
          if (nv.reverted && old && old.source === "learned") {
            void recordParamChange({
              scope: "exit-optimizer",
              paramKey: `tpSl:${nv.grade}:${nv.regime}`,
              oldValue: { tp: old.tp, sl: old.sl, source: "learned" },
              newValue: { tp: nv.tp, sl: nv.sl, source: nv.source, reverted: true },
              reason: `Walk-forward rejected candidate (holdout exp ${nv.holdoutExpectancy ?? "n/a"} vs baseline ${nv.holdoutBaseline ?? "n/a"})`,
              metadata: {
                samples: nv.count,
                candidateTp: nv.candidateTp,
                candidateSl: nv.candidateSl,
                holdoutExpectancy: nv.holdoutExpectancy,
                holdoutBaseline: nv.holdoutBaseline,
              },
            });
            continue;
          }
          if (nv.source === "learned") {
            const oldLearned = old?.source === "learned";
            const tpChanged = !oldLearned || Math.abs((old!.tp) - nv.tp) >= 0.05;
            const slChanged = !oldLearned || Math.abs((old!.sl) - nv.sl) >= 0.05;
            if (tpChanged || slChanged) {
              void recordParamChange({
                scope: "exit-optimizer",
                paramKey: `tpSl:${nv.grade}:${nv.regime}`,
                oldValue: oldLearned ? { tp: old!.tp, sl: old!.sl, source: "learned" } : (old ? { tp: old.tp, sl: old.sl, source: "fallback" } : null),
                newValue: { tp: nv.tp, sl: nv.sl, source: "learned" },
                reason: `Recomputed from ${nv.count} closed trades — grid-search candidate (${nv.candidateTp}/${nv.candidateSl}), holdout exp ${nv.holdoutExpectancy ?? "n/a"} vs baseline ${nv.holdoutBaseline ?? "n/a"}, EMA+10% smoothed`,
                metadata: {
                  samples: nv.count,
                  winRate: nv.winRate,
                  expectancy: nv.expectancy,
                  candidateTp: nv.candidateTp,
                  candidateSl: nv.candidateSl,
                  holdoutExpectancy: nv.holdoutExpectancy,
                  holdoutBaseline: nv.holdoutBaseline,
                  confidence: nv.confidence,
                },
              });
            }
          } else if (old?.source === "learned") {
            void recordParamChange({
              scope: "exit-optimizer",
              paramKey: `tpSl:${nv.grade}:${nv.regime}`,
              oldValue: { tp: old.tp, sl: old.sl, source: "learned" },
              newValue: { tp: nv.tp, sl: nv.sl, source: "fallback" },
              reason: `Reverted to fallback table — only ${nv.count} samples available (need ≥${MIN_SAMPLES})`,
              metadata: { samples: nv.count },
            });
          }
        }
        for (const [k, ov] of prev.entries()) {
          if (!next.has(k) && ov.source === "learned") {
            void recordParamChange({
              scope: "exit-optimizer",
              paramKey: `tpSl:${ov.grade}:${ov.regime}`,
              oldValue: { tp: ov.tp, sl: ov.sl, source: "learned" },
              newValue: { source: "fallback", reason: "no-samples" },
              reason: `Bucket dropped from cache — no recent closed trades`,
              metadata: {},
            });
          }
        }
      }
      cache = next;
      cacheBuiltAtCounter = cur;
      logger.info({ buckets: cache.size, sampledClosed: cur }, "Exit-optimizer cache rebuilt");
    } catch (err) {
      logger.warn({ err }, "Exit-optimizer rebuild failed; keeping previous cache");
      if (!cache) cache = new Map();
    }
  }
  return cache!;
}

export async function getOptimalTpSl(
  grade: string | null,
  regime: string | null,
): Promise<{ tp: number; sl: number; source: "learned" | "fallback"; samples: number }> {
  if (!(await isLearningEnabled())) {
    const fb = adaptiveTpSlForGrade((grade ?? null) as "A+" | "A" | "B" | "C" | null);
    return { tp: fb?.tpPercent ?? 1.0, sl: fb?.slPercent ?? 0.8, source: "fallback", samples: 0 };
  }
  const ov = await getOverride("exit-optimizer", `tpSl:${grade ?? "none"}|${regime ?? "unknown"}`);
  if (ov && ov.pinnedValue && typeof (ov.pinnedValue as { tp?: number }).tp === "number") {
    const pv = ov.pinnedValue as { tp: number; sl: number };
    return { tp: pv.tp, sl: pv.sl, source: "fallback", samples: 0 };
  }
  const c = await ensureCache();
  const exact = c.get(bucketKey(grade, regime));
  if (exact && exact.source === "learned") {
    return { tp: exact.tp, sl: exact.sl, source: "learned", samples: exact.count };
  }
  // Try grade-only aggregate across regimes
  let totalC = 0, totalTp = 0, totalSl = 0, learnedAny = false;
  for (const v of c.values()) {
    if (v.grade === (grade ?? "none") && v.source === "learned") {
      totalTp += v.tp * v.count; totalSl += v.sl * v.count; totalC += v.count; learnedAny = true;
    }
  }
  if (learnedAny && totalC > 0) {
    return {
      tp: Math.round((totalTp / totalC) * 100) / 100,
      sl: Math.round((totalSl / totalC) * 100) / 100,
      source: "learned",
      samples: totalC,
    };
  }
  const fb = adaptiveTpSlForGrade((grade ?? null) as "A+" | "A" | "B" | "C" | null)
    ?? { tpPercent: 1.0, slPercent: 0.8, label: "default" };
  return { tp: fb.tpPercent, sl: fb.slPercent, source: "fallback", samples: exact?.count ?? 0 };
}

export async function getAllBucketStats(): Promise<BucketStats[]> {
  const c = await ensureCache();
  return [...c.values()].sort((a, b) => b.count - a.count);
}

/** Force a rebuild on the next call (used by tests/manual refresh). */
export function invalidateExitOptimizerCache(): void { cache = null; cacheBuiltAtCounter = -1; }
