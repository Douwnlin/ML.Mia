import { db } from "@workspace/db";
import { tradeLessonsTable } from "@workspace/db";
import { eq, asc } from "drizzle-orm";
import { logger } from "./logger.js";

type Mode = "live" | "paper";

const REGIMES = ["bullish_trend", "bearish_trend", "range_bound", "volatile", "unknown"] as const;
type Regime = (typeof REGIMES)[number];

interface TransitionMatrix {
  // matrix[from][to] = count
  counts: Record<Regime, Record<Regime, number>>;
  totals: Record<Regime, number>;
  builtAt: number;
  sampleCount: number;
}

const cache = new Map<Mode, TransitionMatrix>();
const CACHE_MS = 5 * 60_000;

function emptyMatrix(): TransitionMatrix {
  const counts = {} as Record<Regime, Record<Regime, number>>;
  const totals = {} as Record<Regime, number>;
  for (const r of REGIMES) {
    counts[r] = {} as Record<Regime, number>;
    for (const r2 of REGIMES) counts[r][r2] = 0;
    totals[r] = 0;
  }
  return { counts, totals, builtAt: Date.now(), sampleCount: 0 };
}

async function buildMatrix(mode: Mode): Promise<TransitionMatrix> {
  const lessons = await db
    .select()
    .from(tradeLessonsTable)
    .where(eq(tradeLessonsTable.mode, mode))
    .orderBy(asc(tradeLessonsTable.createdAt));
  const m = emptyMatrix();
  // Per-symbol consecutive transitions (regime[i] → regime[i+1] within same symbol)
  const lastBySymbol = new Map<string, Regime>();
  for (const l of lessons) {
    const cur = (REGIMES.includes(l.regime as Regime) ? l.regime : "unknown") as Regime;
    const prev = lastBySymbol.get(l.symbol);
    if (prev) {
      m.counts[prev][cur]++;
      m.totals[prev]++;
      m.sampleCount++;
    }
    lastBySymbol.set(l.symbol, cur);
  }
  m.builtAt = Date.now();
  return m;
}

async function getMatrix(mode: Mode, force = false): Promise<TransitionMatrix> {
  const c = cache.get(mode);
  if (!force && c && Date.now() - c.builtAt < CACHE_MS) return c;
  const m = await buildMatrix(mode);
  cache.set(mode, m);
  return m;
}

export async function predictNextRegime(
  mode: Mode,
  current: string,
): Promise<{
  current: string;
  predicted: Regime;
  prob: number;
  distribution: Array<{ regime: Regime; prob: number; count: number }>;
  sampleCount: number;
  totalFromCurrent: number;
}> {
  const matrix = await getMatrix(mode);
  const cur = (REGIMES.includes(current as Regime) ? current : "unknown") as Regime;
  const total = matrix.totals[cur];
  const distribution = REGIMES.map((r) => {
    const count = matrix.counts[cur][r];
    const prob = total > 0 ? count / total : (r === cur ? 1 : 0);
    return { regime: r, prob, count };
  }).sort((a, b) => b.prob - a.prob);
  const top = distribution[0];
  return {
    current: cur,
    predicted: top.regime,
    prob: top.prob,
    distribution,
    sampleCount: matrix.sampleCount,
    totalFromCurrent: total,
  };
}

export async function rebuildRegimePredictor(mode: Mode): Promise<{ sampleCount: number }> {
  const m = await getMatrix(mode, true);
  logger.info({ mode, samples: m.sampleCount }, "regime predictor rebuilt");
  return { sampleCount: m.sampleCount };
}
