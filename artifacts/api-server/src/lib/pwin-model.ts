import { db } from "@workspace/db";
import { tradeLessonsTable, pwinModelsTable } from "@workspace/db";
import { and, eq, asc, desc } from "drizzle-orm";
import { logger } from "./logger.js";
import type { TechnicalIndicators } from "./trading-engine.js";

/** Capture the indicator fields the p(win) model cares about, at BUY time. */
export function makeEntrySnapshot(ind: TechnicalIndicators): Record<string, number | null> {
  return {
    rsi: ind.rsi,
    macd: ind.macd,
    macdSignal: ind.macdSignal,
    sma20: ind.sma20,
    sma50: ind.sma50,
    bollingerUpper: ind.bollingerUpper,
    bollingerLower: ind.bollingerLower,
    atr: ind.atr,
  };
}

/** Re-expand a saved entry snapshot to the TechnicalIndicators shape, falling
 *  back to current close-time indicators only for fields not present in the
 *  snapshot (so model features stay entry-time but legacy positions still work). */
export function snapshotToIndicators(
  snap: Record<string, number | null> | null | undefined,
  fallback: TechnicalIndicators,
): TechnicalIndicators {
  if (!snap) return fallback;
  const pick = (k: keyof TechnicalIndicators) => {
    const key = k as string;
    return Object.prototype.hasOwnProperty.call(snap, key)
      ? (snap as Record<string, number | null>)[key]
      : fallback[k];
  };
  return {
    rsi: pick("rsi"),
    macd: pick("macd"),
    macdSignal: pick("macdSignal"),
    macdHistogram: fallback.macdHistogram,
    sma20: pick("sma20"),
    sma50: pick("sma50"),
    ema12: fallback.ema12,
    ema26: fallback.ema26,
    bollingerUpper: pick("bollingerUpper"),
    bollingerMiddle: fallback.bollingerMiddle,
    bollingerLower: pick("bollingerLower"),
    atr: pick("atr"),
    volume: fallback.volume,
    volumeSma: fallback.volumeSma,
  };
}

type Mode = "live" | "paper";

const REGIMES = ["bullish_trend", "bearish_trend", "range_bound", "volatile", "unknown"] as const;
const STRATEGIES = ["trend_following", "mean_reversion", "momentum", "breakout", "grid"] as const;

export const FEATURE_NAMES: string[] = [
  ...REGIMES.map((r) => `r_${r}`),
  ...REGIMES.map((r) => `pr_${r}`), // predicted-next regime (Markov)
  ...STRATEGIES.map((s) => `s_${s}`),
  "rsi",
  "macdHist",
  "atrPct",
  "bbPos",
  "recentWinRate",
  "recentExpectancy",
  "lossStreak",
  "hourSin",
  "hourCos",
];

export interface PwinFeatureCtx {
  regime: string;
  strategy: string;
  rsi: number | null;
  macd: number | null;
  macdSignal: number | null;
  bollingerUpper: number | null;
  bollingerLower: number | null;
  atr: number | null;
  price: number;
  recentWinRate: number; // 0..1, 0.5 if no data
  recentExpectancy: number; // pnlPct avg, will clip
  lossStreak: number;
  timestamp?: Date | null;
  /** Markov-predicted next regime; if absent, encoded as all-zeros (no info). */
  predictedNextRegime?: string | null;
}

function oneHot(value: string, options: readonly string[]): number[] {
  const v = options.includes(value as never) ? value : "unknown";
  return options.map((o) => (o === v ? 1 : 0));
}

function clip(x: number, lo: number, hi: number): number {
  return Math.max(lo, Math.min(hi, x));
}

export function buildFeatureVector(ctx: PwinFeatureCtx): number[] {
  const regimeOH = oneHot(ctx.regime, REGIMES);
  // If predictedNextRegime not supplied, encode as all-zeros (no information).
  const nextRegimeOH = ctx.predictedNextRegime
    ? oneHot(ctx.predictedNextRegime, REGIMES)
    : REGIMES.map(() => 0);
  const strategyOH = oneHot(ctx.strategy, STRATEGIES);
  const rsi = ctx.rsi != null ? clip(ctx.rsi / 100, 0, 1) : 0.5;
  const macdHistRaw = ctx.macd != null && ctx.macdSignal != null ? ctx.macd - ctx.macdSignal : 0;
  const macdHist = Math.tanh(macdHistRaw * 2);
  const atrPct = ctx.atr != null && ctx.price > 0 ? clip(ctx.atr / ctx.price, 0, 0.2) / 0.2 : 0;
  let bbPos = 0.5;
  if (ctx.bollingerUpper != null && ctx.bollingerLower != null && ctx.bollingerUpper > ctx.bollingerLower) {
    bbPos = clip((ctx.price - ctx.bollingerLower) / (ctx.bollingerUpper - ctx.bollingerLower), 0, 1);
  }
  const recentWinRate = clip(ctx.recentWinRate, 0, 1);
  const recentExpectancy = clip(ctx.recentExpectancy / 5, -1, 1); // normalize ±5%
  const lossStreak = clip(ctx.lossStreak / 5, 0, 1);
  const hour = (ctx.timestamp ?? new Date()).getUTCHours();
  const hourSin = Math.sin((2 * Math.PI * hour) / 24);
  const hourCos = Math.cos((2 * Math.PI * hour) / 24);
  return [
    ...regimeOH,
    ...nextRegimeOH,
    ...strategyOH,
    rsi,
    macdHist,
    atrPct,
    bbPos,
    recentWinRate,
    recentExpectancy,
    lossStreak,
    hourSin,
    hourCos,
  ];
}

function sigmoid(z: number): number {
  if (z >= 0) {
    const ez = Math.exp(-z);
    return 1 / (1 + ez);
  }
  const ez = Math.exp(z);
  return ez / (1 + ez);
}

interface TrainingRow {
  features: number[];
  label: 0 | 1;
}

async function buildTrainingSet(mode: Mode): Promise<TrainingRow[]> {
  const lessons = await db
    .select()
    .from(tradeLessonsTable)
    .where(eq(tradeLessonsTable.mode, mode))
    .orderBy(asc(tradeLessonsTable.createdAt));
  if (lessons.length === 0) return [];

  // Per-symbol rolling state for recentWinRate / lossStreak / expectancy.
  const histPerSymbol = new Map<string, { wins: number[]; pnls: number[]; lossStreak: number }>();
  // Causal Markov state: incrementally accumulate per-symbol regime transition
  // counts as we replay lessons in chronological order. At each row we compute
  // the Markov-predicted next regime using ONLY transitions observed BEFORE
  // this lesson — no future-label leakage. This mirrors inference behavior of
  // `predictNextRegime`, which queries the current global transition matrix.
  const transitionCounts: Record<string, Record<string, number>> = {};
  const transitionTotals: Record<string, number> = {};
  const lastRegimeForSymbol = new Map<string, string>();
  function predictedNextFor(currentRegime: string): string | null {
    const row = transitionCounts[currentRegime];
    const total = transitionTotals[currentRegime] ?? 0;
    if (!row || total === 0) return null;
    let best: string | null = null;
    let bestCount = -1;
    for (const k of Object.keys(row)) {
      if (row[k] > bestCount) { bestCount = row[k]; best = k; }
    }
    return best;
  }
  const out: TrainingRow[] = [];
  for (const l of lessons) {
    if (l.outcome === "BREAKEVEN") continue;
    const state = histPerSymbol.get(l.symbol) ?? { wins: [], pnls: [], lossStreak: 0 };
    const recentWins = state.wins.slice(-10);
    const recentPnls = state.pnls.slice(-10);
    const recentWinRate = recentWins.length > 0 ? recentWins.reduce((a, b) => a + b, 0) / recentWins.length : 0.5;
    const recentExpectancy = recentPnls.length > 0 ? recentPnls.reduce((a, b) => a + b, 0) / recentPnls.length : 0;
    const snap = (l.signalSnapshot ?? {}) as Record<string, number | null>;
    const ctx: PwinFeatureCtx = {
      regime: l.regime,
      strategy: l.strategy,
      rsi: snap.rsi ?? null,
      macd: snap.macd ?? null,
      macdSignal: snap.macdSignal ?? null,
      bollingerUpper: snap.bollingerUpper ?? null,
      bollingerLower: snap.bollingerLower ?? null,
      atr: snap.atr ?? null,
      price: l.entryPrice,
      recentWinRate,
      recentExpectancy,
      lossStreak: state.lossStreak,
      // Use entry time (close time minus hold duration) so hourSin/hourCos
      // at training matches the buy-time hour used at inference.
      timestamp: new Date(l.createdAt.getTime() - (l.holdSeconds ?? 0) * 1000),
      // Causal: prediction uses transitions observed strictly before this row.
      predictedNextRegime: predictedNextFor(l.regime),
    };
    out.push({ features: buildFeatureVector(ctx), label: l.outcome === "WIN" ? 1 : 0 });
    // update rolling state AFTER using it (no leakage)
    state.wins.push(l.outcome === "WIN" ? 1 : 0);
    state.pnls.push(l.pnlPct);
    state.lossStreak = l.outcome === "WIN" ? 0 : state.lossStreak + 1;
    histPerSymbol.set(l.symbol, state);
    // Update Markov transition counts AFTER using prediction — this row's
    // (prevRegime → currentRegime) transition becomes part of the history
    // used for SUBSEQUENT rows, never the current one.
    const prevR = lastRegimeForSymbol.get(l.symbol);
    if (prevR) {
      transitionCounts[prevR] ??= {};
      transitionCounts[prevR][l.regime] = (transitionCounts[prevR][l.regime] ?? 0) + 1;
      transitionTotals[prevR] = (transitionTotals[prevR] ?? 0) + 1;
    }
    lastRegimeForSymbol.set(l.symbol, l.regime);
  }
  return out;
}

interface TrainResult {
  weights: number[];
  bias: number;
  accuracy: number;
  brierScore: number;
  sampleCount: number;
}

function trainLogisticRegression(rows: TrainingRow[], iterations = 500, lr = 0.1, l2 = 0.001): TrainResult | null {
  if (rows.length < 30) return null;
  const n = rows.length;
  const dim = rows[0].features.length;
  const weights = new Array(dim).fill(0);
  let bias = 0;
  for (let it = 0; it < iterations; it++) {
    const grad = new Array(dim).fill(0);
    let gradB = 0;
    for (const row of rows) {
      let z = bias;
      for (let i = 0; i < dim; i++) z += weights[i] * row.features[i];
      const p = sigmoid(z);
      const err = p - row.label;
      for (let i = 0; i < dim; i++) grad[i] += err * row.features[i];
      gradB += err;
    }
    for (let i = 0; i < dim; i++) {
      weights[i] -= lr * (grad[i] / n + l2 * weights[i]);
    }
    bias -= lr * (gradB / n);
  }
  // Eval
  let correct = 0;
  let brier = 0;
  for (const row of rows) {
    let z = bias;
    for (let i = 0; i < dim; i++) z += weights[i] * row.features[i];
    const p = sigmoid(z);
    const pred = p >= 0.5 ? 1 : 0;
    if (pred === row.label) correct++;
    brier += (p - row.label) ** 2;
  }
  return {
    weights,
    bias,
    accuracy: correct / n,
    brierScore: brier / n,
    sampleCount: n,
  };
}

export async function trainPwinModel(mode: Mode): Promise<TrainResult & { skipped?: string }> {
  const rows = await buildTrainingSet(mode);
  const trained = trainLogisticRegression(rows);
  if (!trained) {
    return {
      weights: [],
      bias: 0,
      accuracy: 0,
      brierScore: 0,
      sampleCount: rows.length,
      skipped: rows.length < 30 ? `not enough samples (${rows.length} < 30)` : "training failed",
    };
  }
  const weightsObj: Record<string, number> = {};
  for (let i = 0; i < FEATURE_NAMES.length; i++) weightsObj[FEATURE_NAMES[i]] = trained.weights[i];
  await db
    .insert(pwinModelsTable)
    .values({
      mode,
      weights: weightsObj,
      bias: trained.bias,
      featureNames: FEATURE_NAMES,
      sampleCount: trained.sampleCount,
      accuracy: trained.accuracy,
      brierScore: trained.brierScore,
      trainedAt: new Date(),
    })
    .onConflictDoUpdate({
      target: pwinModelsTable.mode,
      set: {
        weights: weightsObj,
        bias: trained.bias,
        featureNames: FEATURE_NAMES,
        sampleCount: trained.sampleCount,
        accuracy: trained.accuracy,
        brierScore: trained.brierScore,
        trainedAt: new Date(),
      },
    });
  // bust cache
  modelCache.delete(mode);
  logger.info({ mode, samples: trained.sampleCount, accuracy: trained.accuracy, brier: trained.brierScore }, "pwin model trained");
  return trained;
}

interface CachedModel {
  weights: number[];
  bias: number;
  featureNames: string[];
  accuracy: number;
  brierScore: number;
  sampleCount: number;
  trainedAt: Date;
  cachedAt: number;
}

const modelCache = new Map<Mode, CachedModel>();
const CACHE_MS = 60_000;

async function loadModel(mode: Mode): Promise<CachedModel | null> {
  const cached = modelCache.get(mode);
  if (cached && Date.now() - cached.cachedAt < CACHE_MS) return cached;
  const rows = await db.select().from(pwinModelsTable).where(eq(pwinModelsTable.mode, mode));
  const row = rows[0];
  if (!row) return null;
  const featureNames = (row.featureNames ?? []) as string[];
  const weightsObj = (row.weights ?? {}) as Record<string, number>;
  const weights = featureNames.map((n) => weightsObj[n] ?? 0);
  const m: CachedModel = {
    weights,
    bias: row.bias,
    featureNames,
    accuracy: row.accuracy,
    brierScore: row.brierScore,
    sampleCount: row.sampleCount,
    trainedAt: row.trainedAt,
    cachedAt: Date.now(),
  };
  modelCache.set(mode, m);
  return m;
}

export async function getPwinModelSummary(mode: Mode): Promise<{
  exists: boolean;
  accuracy: number;
  brierScore: number;
  sampleCount: number;
  trainedAt: string | null;
  weights: Record<string, number>;
  bias: number;
  featureNames: string[];
} | null> {
  const m = await loadModel(mode);
  if (!m) return { exists: false, accuracy: 0, brierScore: 0, sampleCount: 0, trainedAt: null, weights: {}, bias: 0, featureNames: FEATURE_NAMES };
  const weightsObj: Record<string, number> = {};
  for (let i = 0; i < m.featureNames.length; i++) weightsObj[m.featureNames[i]] = m.weights[i];
  return {
    exists: true,
    accuracy: m.accuracy,
    brierScore: m.brierScore,
    sampleCount: m.sampleCount,
    trainedAt: m.trainedAt.toISOString(),
    weights: weightsObj,
    bias: m.bias,
    featureNames: m.featureNames,
  };
}

export async function predictPwin(mode: Mode, ctx: PwinFeatureCtx): Promise<{ pwin: number; modelExists: boolean; accuracy: number; sampleCount: number }> {
  const m = await loadModel(mode);
  if (!m) return { pwin: 0.5, modelExists: false, accuracy: 0, sampleCount: 0 };
  const features = buildFeatureVector(ctx);
  let z = m.bias;
  // Use the model's stored featureNames to map; if they match current FEATURE_NAMES (same order), this is direct.
  if (m.featureNames.length === features.length && m.featureNames.every((n, i) => n === FEATURE_NAMES[i])) {
    for (let i = 0; i < features.length; i++) z += m.weights[i] * features[i];
  } else {
    // Fallback: name-based lookup.
    const idxByName = new Map(FEATURE_NAMES.map((n, i) => [n, i] as const));
    for (let i = 0; i < m.featureNames.length; i++) {
      const idx = idxByName.get(m.featureNames[i]);
      if (idx == null) continue;
      z += m.weights[i] * features[idx];
    }
  }
  return { pwin: sigmoid(z), modelExists: true, accuracy: m.accuracy, sampleCount: m.sampleCount };
}

// ---- Per-symbol rolling helpers (for inference at BUY time) ---------------
// Lightweight 30s cache keyed by mode+symbol — avoids hammering the DB during
// /run-all sweeps that query stats for every symbol.
const recentStatsCache = new Map<string, { stats: { winRate: number; expectancy: number; lossStreak: number }; cachedAt: number }>();
const RECENT_STATS_TTL_MS = 30_000;

export async function getRecentSymbolStats(mode: Mode, symbol: string, limit = 10): Promise<{ winRate: number; expectancy: number; lossStreak: number }> {
  const cacheKey = `${mode}:${symbol}:${limit}`;
  const cached = recentStatsCache.get(cacheKey);
  if (cached && Date.now() - cached.cachedAt < RECENT_STATS_TTL_MS) return cached.stats;
  // Pull only the most-recent N lessons for this symbol+mode in SQL.
  const recent = await db
    .select({ outcome: tradeLessonsTable.outcome, pnlPct: tradeLessonsTable.pnlPct })
    .from(tradeLessonsTable)
    .where(and(eq(tradeLessonsTable.mode, mode), eq(tradeLessonsTable.symbol, symbol)))
    .orderBy(desc(tradeLessonsTable.createdAt))
    .limit(limit);
  const decisive = recent.filter((l) => l.outcome !== "BREAKEVEN");
  if (decisive.length === 0) {
    const empty = { winRate: 0.5, expectancy: 0, lossStreak: 0 };
    recentStatsCache.set(cacheKey, { stats: empty, cachedAt: Date.now() });
    return empty;
  }
  const wins = decisive.filter((l) => l.outcome === "WIN").length;
  const winRate = wins / decisive.length;
  const expectancy = decisive.reduce((s, l) => s + l.pnlPct, 0) / decisive.length;
  let lossStreak = 0;
  // recent[] is desc — count consecutive LOSS from the most recent backwards.
  for (const l of recent) {
    if (l.outcome === "LOSS") lossStreak++;
    else break;
  }
  const stats = { winRate, expectancy, lossStreak };
  recentStatsCache.set(cacheKey, { stats, cachedAt: Date.now() });
  return stats;
}

export function invalidateRecentStatsCache(mode?: Mode, symbol?: string): void {
  if (!mode) { recentStatsCache.clear(); return; }
  for (const key of recentStatsCache.keys()) {
    if (key.startsWith(`${mode}:${symbol ?? ""}`)) recentStatsCache.delete(key);
  }
}

// ---- Throttled retrain scheduler -----------------------------------------
const lastRetrainAt: Record<Mode, number> = { live: 0, paper: 0 };
const retrainInFlight: Record<Mode, boolean> = { live: false, paper: false };
const RETRAIN_THROTTLE_MS = 5 * 60_000;

export function schedulePwinRetrain(mode: Mode): void {
  if (retrainInFlight[mode]) return;
  if (Date.now() - lastRetrainAt[mode] < RETRAIN_THROTTLE_MS) return;
  retrainInFlight[mode] = true;
  lastRetrainAt[mode] = Date.now();
  trainPwinModel(mode)
    .catch((err) => logger.warn({ err, mode }, "pwin retrain failed"))
    .finally(() => {
      retrainInFlight[mode] = false;
    });
}

// ---- Threshold (parameter override) --------------------------------------
import { getOverride, setOverride } from "./parameter-overrides.js";

const PWIN_SCOPE = "pwin-model";
const PWIN_KEY = "minPwin";

export async function getMinPwinThreshold(mode: Mode): Promise<number> {
  const ov = await getOverride(PWIN_SCOPE, `${PWIN_KEY}:${mode}`);
  if (ov && typeof ov.pinnedValue === "number") return ov.pinnedValue;
  return 0; // default disabled
}

export async function setMinPwinThreshold(mode: Mode, value: number, source: "manual" | "auto" = "manual"): Promise<void> {
  await setOverride({
    scope: PWIN_SCOPE,
    paramKey: `${PWIN_KEY}:${mode}`,
    pinnedValue: clip(value, 0, 1),
    reason: `pwin gate threshold updated (${source})`,
  });
}
