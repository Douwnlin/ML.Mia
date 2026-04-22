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

export interface BucketStats {
  key: string;            // "<grade>|<regime>"
  grade: string;
  regime: string;
  count: number;
  avgMfe: number;
  p70Mfe: number;
  p80Mfe: number;
  avgMae: number;
  p80Mae: number;
  p90Mae: number;
  winRate: number;
  expectancy: number;     // (winRate*avgWin) - (lossRate*|avgLoss|)
  tp: number;             // recommended take-profit %
  sl: number;             // recommended stop-loss %
  source: "learned" | "fallback";
}

let cache: Map<string, BucketStats> | null = null;
let cacheBuiltAtCounter = -1;

function percentile(sortedAsc: number[], p: number): number {
  if (sortedAsc.length === 0) return 0;
  const idx = Math.min(sortedAsc.length - 1, Math.max(0, Math.floor(p * (sortedAsc.length - 1))));
  return sortedAsc[idx];
}

function bucketKey(grade: string | null, regime: string | null): string {
  return `${grade ?? "none"}|${regime ?? "unknown"}`;
}

async function rebuildCache(): Promise<Map<string, BucketStats>> {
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
    const mfes = arr.map(r => r.mfePercent).sort((a, b) => a - b);
    const maesAbs = arr.map(r => Math.abs(r.maePercent)).sort((a, b) => a - b);
    const wins = arr.filter(r => r.pnl > 0);
    const losses = arr.filter(r => r.pnl < 0);
    const winRate = arr.length > 0 ? wins.length / arr.length : 0;
    const avgWin = wins.length > 0 ? wins.reduce((s, r) => s + r.pnlPercent, 0) / wins.length : 0;
    const avgLoss = losses.length > 0 ? losses.reduce((s, r) => s + r.pnlPercent, 0) / losses.length : 0;
    const expectancy = (winRate * avgWin) + ((1 - winRate) * avgLoss);

    const avgMfe = mfes.reduce((s, v) => s + v, 0) / mfes.length;
    const avgMae = -(maesAbs.reduce((s, v) => s + v, 0) / maesAbs.length);
    const p70Mfe = percentile(mfes, 0.70);
    const p80Mfe = percentile(mfes, 0.80);
    const p80Mae = percentile(maesAbs, 0.80);
    const p90Mae = percentile(maesAbs, 0.90);

    const enoughSamples = arr.length >= MIN_SAMPLES;
    let tp: number;
    let sl: number;
    let source: "learned" | "fallback";
    if (enoughSamples && p70Mfe > 0.1) {
      // TP at 70th-percentile MFE (most winners reach it); SL at 80th-percentile MAE (cuts the tail).
      tp = Math.max(0.3, Math.round(p70Mfe * 100) / 100);
      sl = Math.max(0.3, Math.round(p80Mae * 100) / 100);
      // Regime overlay: tighten in range, loosen in trend.
      if (regime === "range_bound") { tp = tp * 0.85; sl = sl * 0.85; }
      if (regime === "bullish_trend") { tp = tp * 1.15; }
      if (regime === "bearish_trend") { sl = sl * 1.15; }
      source = "learned";
    } else {
      const fb = adaptiveTpSlForGrade(grade as "A+" | "A" | "B" | "C" | null);
      tp = fb.tpPercent;
      sl = fb.slPercent;
      source = "fallback";
    }

    out.set(k, {
      key: k, grade, regime, count: arr.length,
      avgMfe, p70Mfe, p80Mfe, avgMae, p80Mae: -p80Mae, p90Mae: -p90Mae,
      winRate, expectancy,
      tp: Math.round(tp * 100) / 100,
      sl: Math.round(sl * 100) / 100,
      source,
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
      // Audit-log bucket changes (TP/SL moves ≥0.05%, learned↔fallback transitions, removals).
      if (prev) {
        for (const [k, nv] of next.entries()) {
          const old = prev.get(k);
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
                reason: `Recomputed from ${nv.count} closed trades (winRate ${(nv.winRate * 100).toFixed(1)}%, expectancy ${nv.expectancy.toFixed(3)}%)`,
                metadata: { samples: nv.count, winRate: nv.winRate, expectancy: nv.expectancy },
              });
            }
          } else if (old?.source === "learned") {
            // learned → fallback transition (sample count dropped or rebuild reset)
            void recordParamChange({
              scope: "exit-optimizer",
              paramKey: `tpSl:${nv.grade}:${nv.regime}`,
              oldValue: { tp: old.tp, sl: old.sl, source: "learned" },
              newValue: { tp: nv.tp, sl: nv.sl, source: "fallback" },
              reason: `Reverted to fallback table — only ${nv.count} samples available (need ≥20)`,
              metadata: { samples: nv.count },
            });
          }
        }
        // Buckets that disappeared entirely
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
  // Master kill switch: when learning disabled, always return fallback table.
  if (!(await isLearningEnabled())) {
    const fb = adaptiveTpSlForGrade((grade ?? null) as "A+" | "A" | "B" | "C" | null);
    return { tp: fb.tpPercent, sl: fb.slPercent, source: "fallback", samples: 0 };
  }
  // Manual override for this bucket?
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
    // Default TP/SL when no grade is available (e.g. external model unavailable).
    ?? { tpPercent: 1.0, slPercent: 0.8, label: "default" };
  return { tp: fb.tpPercent, sl: fb.slPercent, source: "fallback", samples: exact?.count ?? 0 };
}

export async function getAllBucketStats(): Promise<BucketStats[]> {
  const c = await ensureCache();
  return [...c.values()].sort((a, b) => b.count - a.count);
}

/** Force a rebuild on the next call (used by tests/manual refresh). */
export function invalidateExitOptimizerCache(): void { cache = null; cacheBuiltAtCounter = -1; }
