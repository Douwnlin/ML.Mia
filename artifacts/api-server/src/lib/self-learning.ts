import { db, tradesTable, strategyMemoryTable, tradeLessonsTable, positionsTable } from "@workspace/db";
import { eq, and, desc, sql } from "drizzle-orm";
import type { TechnicalIndicators, Signal } from "./trading-engine.js";
import { isLearningEnabled } from "./learning-control.js";

const STRATEGIES = ["momentum", "mean_reversion", "trend_following", "breakout"] as const;
export type Strategy = typeof STRATEGIES[number];

export type Regime = "bullish_trend" | "bearish_trend" | "range_bound" | "volatile" | "unknown";

const REGIMES = ["bullish_trend", "bearish_trend", "range_bound", "volatile", "unknown"] as const;
/** Runtime guard so legacy/dirty `regime_at_entry` text from positions is
 *  always coerced to a valid Regime (falls back to "unknown") before being
 *  written into strategy memory or trade lessons. */
export function coerceRegime(value: string | null | undefined): Regime {
  return REGIMES.includes(value as Regime) ? (value as Regime) : "unknown";
}

const EXPLORATION_RATE = 0.10;
const MIN_SAMPLES_FOR_TRUST = 5;
const SUPPRESS_WIN_RATE = 0.30;
const BOOST_WIN_RATE = 0.65;

export function detectRegime(indicators: TechnicalIndicators, currentPrice: number): Regime {
  const { sma20, sma50, bollingerUpper, bollingerLower, atr } = indicators;
  if (sma20 === null || sma50 === null) return "unknown";

  const trendStrength = (sma20 - sma50) / sma50;
  const isUptrend = currentPrice > sma20 && sma20 > sma50;
  const isDowntrend = currentPrice < sma20 && sma20 < sma50;

  let bandWidthPct = 0;
  if (bollingerUpper !== null && bollingerLower !== null) {
    bandWidthPct = (bollingerUpper - bollingerLower) / currentPrice;
  }
  const atrPct = atr !== null ? atr / currentPrice : 0;

  if (atrPct > 0.04 || bandWidthPct > 0.10) return "volatile";
  if (isUptrend && trendStrength > 0.005) return "bullish_trend";
  if (isDowntrend && trendStrength < -0.005) return "bearish_trend";
  return "range_bound";
}

export interface MemoryEntry {
  strategy: string;
  symbol: string;
  regime: string;
  mode: string;
  wins: number;
  losses: number;
  sampleCount: number;
  totalPnl: number;
  totalPnlPct: number;
  winRate: number;
  avgPnlPct: number;
  expectancy: number;
}

export async function getMemory(strategy: string, symbol: string, regime: string, mode: string): Promise<MemoryEntry | null> {
  const rows = await db.select().from(strategyMemoryTable).where(
    and(
      eq(strategyMemoryTable.strategy, strategy),
      eq(strategyMemoryTable.symbol, symbol),
      eq(strategyMemoryTable.regime, regime),
      eq(strategyMemoryTable.mode, mode),
    )
  ).limit(1);
  if (rows.length === 0) return null;
  return toMemoryEntry(rows[0]);
}

function toMemoryEntry(r: typeof strategyMemoryTable.$inferSelect): MemoryEntry {
  const winRate = r.sampleCount > 0 ? r.wins / r.sampleCount : 0;
  const avgPnlPct = r.sampleCount > 0 ? r.totalPnlPct / r.sampleCount : 0;
  return {
    strategy: r.strategy,
    symbol: r.symbol,
    regime: r.regime,
    mode: r.mode,
    wins: r.wins,
    losses: r.losses,
    sampleCount: r.sampleCount,
    totalPnl: r.totalPnl,
    totalPnlPct: r.totalPnlPct,
    winRate,
    avgPnlPct,
    expectancy: winRate * Math.max(0, avgPnlPct) - (1 - winRate) * Math.abs(Math.min(0, avgPnlPct)),
  };
}

export async function getMemoryByMode(mode: string): Promise<MemoryEntry[]> {
  const rows = mode === "all"
    ? await db.select().from(strategyMemoryTable)
    : await db.select().from(strategyMemoryTable).where(eq(strategyMemoryTable.mode, mode));
  if (mode !== "all") {
    return rows.map(toMemoryEntry).sort((a, b) => b.expectancy - a.expectancy);
  }
  // Aggregate paper + live entries on the same (strategy, symbol, regime)
  type Agg = {
    strategy: string; symbol: string; regime: string;
    wins: number; losses: number; sampleCount: number;
    totalPnl: number; totalPnlPct: number;
    bestPnlPct: number; worstPnlPct: number;
  };
  const map = new Map<string, Agg>();
  for (const r of rows) {
    const k = `${r.strategy}|${r.symbol}|${r.regime}`;
    const cur = map.get(k);
    if (!cur) {
      map.set(k, {
        strategy: r.strategy, symbol: r.symbol, regime: r.regime,
        wins: r.wins, losses: r.losses, sampleCount: r.sampleCount,
        totalPnl: r.totalPnl, totalPnlPct: r.totalPnlPct,
        bestPnlPct: r.bestPnlPct, worstPnlPct: r.worstPnlPct,
      });
    } else {
      cur.wins += r.wins; cur.losses += r.losses; cur.sampleCount += r.sampleCount;
      cur.totalPnl += r.totalPnl; cur.totalPnlPct += r.totalPnlPct;
      cur.bestPnlPct = Math.max(cur.bestPnlPct, r.bestPnlPct);
      cur.worstPnlPct = Math.min(cur.worstPnlPct, r.worstPnlPct);
    }
  }
  return Array.from(map.values()).map(a => {
    const winRate = a.sampleCount > 0 ? a.wins / a.sampleCount : 0;
    const avgPnlPct = a.sampleCount > 0 ? a.totalPnlPct / a.sampleCount : 0;
    return {
      strategy: a.strategy, symbol: a.symbol, regime: a.regime, mode: "all",
      wins: a.wins, losses: a.losses, sampleCount: a.sampleCount,
      totalPnl: a.totalPnl, totalPnlPct: a.totalPnlPct,
      winRate, avgPnlPct,
      expectancy: winRate * Math.max(0, avgPnlPct) - (1 - winRate) * Math.abs(Math.min(0, avgPnlPct)),
    } as MemoryEntry;
  }).sort((a, b) => b.expectancy - a.expectancy);
}

export async function pickStrategyForContext(
  symbol: string,
  regime: Regime,
  mode: "live" | "paper",
): Promise<{ strategy: string; rationale: string }> {
  const rows = await db.select().from(strategyMemoryTable).where(
    and(
      eq(strategyMemoryTable.symbol, symbol),
      eq(strategyMemoryTable.regime, regime),
      eq(strategyMemoryTable.mode, mode),
    )
  );

  if (Math.random() < EXPLORATION_RATE || rows.length === 0) {
    const choice = STRATEGIES[Math.floor(Math.random() * STRATEGIES.length)];
    return { strategy: choice, rationale: `[LEARN] exploring "${choice}" (${rows.length === 0 ? "no memory yet for " : "ε-greedy "}${symbol}/${regime})` };
  }

  const candidates = rows.map(toMemoryEntry);
  const strategiesPresent = new Set(candidates.map(c => c.strategy));
  const untried = STRATEGIES.filter(s => !strategiesPresent.has(s));
  if (untried.length > 0) {
    const choice = untried[Math.floor(Math.random() * untried.length)];
    return { strategy: choice, rationale: `[LEARN] trying untested "${choice}" for ${symbol}/${regime}` };
  }

  const ranked = candidates
    .map(c => ({ c, score: c.winRate * 0.6 + Math.tanh(c.expectancy / 5) * 0.4 + (c.sampleCount < MIN_SAMPLES_FOR_TRUST ? 0.05 : 0) }))
    .sort((a, b) => b.score - a.score);
  const top = ranked[0].c;
  return {
    strategy: top.strategy,
    rationale: `[LEARN] "${top.strategy}" has ${(top.winRate * 100).toFixed(0)}% win rate (${top.wins}W/${top.losses}L, avg ${top.avgPnlPct.toFixed(2)}%) for ${symbol}/${regime}`,
  };
}

export interface AdjustedSignal {
  signal: Signal;
  confidence: number;
  reasoning: string[];
  suppressed: boolean;
}

export async function applyMemoryToSignal(
  base: { signal: Signal; confidence: number; reasoning: string[] },
  strategy: string,
  symbol: string,
  regime: Regime,
  mode: "live" | "paper",
): Promise<AdjustedSignal> {
  const mem = await getMemory(strategy, symbol, regime, mode);
  const reasoning = [...base.reasoning];
  let signal = base.signal;
  let confidence = base.confidence;
  let suppressed = false;

  // Master kill switch: skip memory application entirely when learning is disabled.
  if (!(await isLearningEnabled())) {
    reasoning.push(`[LEARN] disabled by master switch — base signal used as-is`);
    return { signal, confidence, reasoning, suppressed };
  }

  if (!mem || mem.sampleCount < MIN_SAMPLES_FOR_TRUST) {
    if (mem) reasoning.push(`[LEARN] limited memory (${mem.sampleCount} closed trades) — using base signal as-is`);
    return { signal, confidence, reasoning, suppressed };
  }

  if (signal === "BUY" && mem.winRate < SUPPRESS_WIN_RATE) {
    signal = "HOLD";
    suppressed = true;
    reasoning.push(`[LEARN] SUPPRESSED BUY: "${strategy}" only wins ${(mem.winRate * 100).toFixed(0)}% on ${symbol}/${regime} (${mem.wins}W/${mem.losses}L)`);
  } else if (signal === "BUY" && mem.winRate >= BOOST_WIN_RATE) {
    confidence = Math.min(1, confidence * 1.25);
    reasoning.push(`[LEARN] BOOSTED confidence: "${strategy}" wins ${(mem.winRate * 100).toFixed(0)}% on ${symbol}/${regime}`);
  } else if (signal === "BUY") {
    reasoning.push(`[LEARN] memory: ${mem.wins}W/${mem.losses}L (${(mem.winRate * 100).toFixed(0)}% win rate) — neutral`);
  }

  if (signal === "SELL" && mem.totalPnlPct < 0 && mem.sampleCount >= MIN_SAMPLES_FOR_TRUST) {
    confidence = Math.min(1, confidence * 1.15);
    reasoning.push(`[LEARN] strengthened SELL: this strategy/regime has been net-losing — exit faster`);
  }

  return { signal, confidence: Math.round(confidence * 100) / 100, reasoning, suppressed };
}

function generateLessonText(opts: {
  strategy: string;
  symbol: string;
  regime: Regime;
  pnlPct: number;
  outcome: "WIN" | "LOSS" | "BREAKEVEN";
  indicators: TechnicalIndicators;
}): string {
  const { strategy, symbol, regime, pnlPct, outcome, indicators } = opts;
  const rsiTag = indicators.rsi !== null ? (indicators.rsi < 30 ? "oversold-RSI" : indicators.rsi > 70 ? "overbought-RSI" : "neutral-RSI") : "no-RSI";
  if (outcome === "WIN") {
    return `${strategy} won ${pnlPct.toFixed(2)}% on ${symbol} during ${regime} regime (entry ${rsiTag}). Pattern reinforced.`;
  }
  if (outcome === "LOSS") {
    return `${strategy} lost ${Math.abs(pnlPct).toFixed(2)}% on ${symbol} during ${regime} (entry ${rsiTag}). Will reduce confidence in this setup; if pattern repeats, BUYs will be suppressed.`;
  }
  return `${strategy} closed flat on ${symbol} during ${regime} — no strong signal either way.`;
}

export async function recordOutcome(opts: {
  symbol: string;
  strategy: string;
  mode: "live" | "paper";
  entryPrice: number;
  exitPrice: number;
  quantity: number;
  pnl: number;
  regime: Regime;
  indicators: TechnicalIndicators;
  holdSeconds: number;
}): Promise<void> {
  // Master kill switch: when learning is disabled, do not write to memory or lessons.
  if (!(await isLearningEnabled())) return;
  const { symbol, mode, entryPrice, exitPrice, pnl, regime, indicators, holdSeconds } = opts;
  let { strategy } = opts;
  if (!STRATEGIES.includes(strategy as Strategy)) {
    if (strategy === "auto") {
      try {
        const { pickBestStrategy } = await import("./strategy-picker.js");
        strategy = await pickBestStrategy(mode);
      } catch { strategy = "trend_following"; }
    } else if (strategy === "manual" || !strategy) {
      strategy = "trend_following";
    }
    if (!STRATEGIES.includes(strategy as Strategy)) strategy = "trend_following";
  }

  const pnlPct = entryPrice > 0 ? ((exitPrice - entryPrice) / entryPrice) * 100 : 0;
  const outcome: "WIN" | "LOSS" | "BREAKEVEN" = pnl > 0.005 ? "WIN" : pnl < -0.005 ? "LOSS" : "BREAKEVEN";
  const lesson = generateLessonText({ strategy, symbol, regime, pnlPct, outcome, indicators });

  await db.insert(strategyMemoryTable).values({
    strategy, symbol, regime, mode,
    wins: outcome === "WIN" ? 1 : 0,
    losses: outcome === "LOSS" ? 1 : 0,
    totalPnl: pnl,
    totalPnlPct: pnlPct,
    sampleCount: 1,
    bestPnlPct: pnlPct,
    worstPnlPct: pnlPct,
  }).onConflictDoUpdate({
    target: [strategyMemoryTable.strategy, strategyMemoryTable.symbol, strategyMemoryTable.regime, strategyMemoryTable.mode],
    set: {
      wins: sql`${strategyMemoryTable.wins} + ${outcome === "WIN" ? 1 : 0}`,
      losses: sql`${strategyMemoryTable.losses} + ${outcome === "LOSS" ? 1 : 0}`,
      totalPnl: sql`${strategyMemoryTable.totalPnl} + ${pnl}`,
      totalPnlPct: sql`${strategyMemoryTable.totalPnlPct} + ${pnlPct}`,
      sampleCount: sql`${strategyMemoryTable.sampleCount} + 1`,
      bestPnlPct: sql`GREATEST(${strategyMemoryTable.bestPnlPct}, ${pnlPct})`,
      worstPnlPct: sql`LEAST(${strategyMemoryTable.worstPnlPct}, ${pnlPct})`,
      lastUpdated: new Date(),
    },
  });

  await db.insert(tradeLessonsTable).values({
    symbol, strategy, regime, mode,
    outcome,
    entryPrice, exitPrice,
    pnl, pnlPct,
    holdSeconds,
    signalSnapshot: {
      rsi: indicators.rsi,
      macd: indicators.macd,
      macdSignal: indicators.macdSignal,
      sma20: indicators.sma20,
      sma50: indicators.sma50,
      bollingerUpper: indicators.bollingerUpper,
      bollingerLower: indicators.bollingerLower,
      atr: indicators.atr,
    },
    lesson,
  });
}

export async function getRecentLessons(limit = 50, mode?: string) {
  const q = mode
    ? db.select().from(tradeLessonsTable).where(eq(tradeLessonsTable.mode, mode))
    : db.select().from(tradeLessonsTable);
  return q.orderBy(desc(tradeLessonsTable.createdAt)).limit(Math.min(limit, 200));
}

export async function getOverallLearningStats(mode: "live" | "paper" | "all") {
  const rows = mode === "all"
    ? await db.select().from(strategyMemoryTable)
    : await db.select().from(strategyMemoryTable).where(eq(strategyMemoryTable.mode, mode));
  const totalWins = rows.reduce((s, r) => s + r.wins, 0);
  const totalLosses = rows.reduce((s, r) => s + r.losses, 0);
  const totalSamples = rows.reduce((s, r) => s + r.sampleCount, 0);
  const totalPnl = rows.reduce((s, r) => s + r.totalPnl, 0);
  const winRate = totalSamples > 0 ? totalWins / totalSamples : 0;

  const byStrategy = new Map<string, { wins: number; losses: number; samples: number; pnl: number }>();
  for (const r of rows) {
    const cur = byStrategy.get(r.strategy) ?? { wins: 0, losses: 0, samples: 0, pnl: 0 };
    cur.wins += r.wins; cur.losses += r.losses; cur.samples += r.sampleCount; cur.pnl += r.totalPnl;
    byStrategy.set(r.strategy, cur);
  }

  const byRegime = new Map<string, { wins: number; losses: number; samples: number; pnl: number }>();
  for (const r of rows) {
    const cur = byRegime.get(r.regime) ?? { wins: 0, losses: 0, samples: 0, pnl: 0 };
    cur.wins += r.wins; cur.losses += r.losses; cur.samples += r.sampleCount; cur.pnl += r.totalPnl;
    byRegime.set(r.regime, cur);
  }

  const bySymbol = new Map<string, { wins: number; losses: number; samples: number; pnl: number; bestStrategy: string; bestStrategyWinRate: number }>();
  const symbolStrategy = new Map<string, Map<string, { wins: number; samples: number }>>();
  for (const r of rows) {
    const cur = bySymbol.get(r.symbol) ?? { wins: 0, losses: 0, samples: 0, pnl: 0, bestStrategy: "", bestStrategyWinRate: 0 };
    cur.wins += r.wins; cur.losses += r.losses; cur.samples += r.sampleCount; cur.pnl += r.totalPnl;
    bySymbol.set(r.symbol, cur);

    const inner = symbolStrategy.get(r.symbol) ?? new Map<string, { wins: number; samples: number }>();
    const ic = inner.get(r.strategy) ?? { wins: 0, samples: 0 };
    ic.wins += r.wins; ic.samples += r.sampleCount;
    inner.set(r.strategy, ic);
    symbolStrategy.set(r.symbol, inner);
  }
  for (const [sym, agg] of bySymbol.entries()) {
    const inner = symbolStrategy.get(sym);
    if (!inner) continue;
    let bestRate = -1; let best = "";
    for (const [strat, v] of inner.entries()) {
      if (v.samples === 0) continue;
      const wr = v.wins / v.samples;
      if (wr > bestRate) { bestRate = wr; best = strat; }
    }
    agg.bestStrategy = best;
    agg.bestStrategyWinRate = bestRate >= 0 ? bestRate : 0;
  }

  return {
    mode,
    totalWins, totalLosses, totalSamples, totalPnl, winRate,
    memoryEntries: rows.length,
    byStrategy: Array.from(byStrategy.entries()).map(([k, v]) => ({
      strategy: k, ...v, winRate: v.samples > 0 ? v.wins / v.samples : 0,
    })).sort((a, b) => b.winRate - a.winRate),
    byRegime: Array.from(byRegime.entries()).map(([k, v]) => ({
      regime: k, ...v, winRate: v.samples > 0 ? v.wins / v.samples : 0,
    })).sort((a, b) => b.winRate - a.winRate),
    bySymbol: Array.from(bySymbol.entries()).map(([k, v]) => ({
      symbol: k, ...v, winRate: v.samples > 0 ? v.wins / v.samples : 0,
      avgPnl: v.samples > 0 ? v.pnl / v.samples : 0,
    })).sort((a, b) => b.pnl - a.pnl),
  };
}

export async function backfillFromTrades(mode: "live" | "paper"): Promise<number> {
  const existing = await db.select({ c: sql<number>`count(*)::int` }).from(strategyMemoryTable).where(eq(strategyMemoryTable.mode, mode));
  if ((existing[0]?.c ?? 0) > 0) return 0;

  const closed = await db.select().from(tradesTable).where(
    and(eq(tradesTable.mode, mode), eq(tradesTable.action, "SELL"))
  );
  let count = 0;
  for (const t of closed) {
    if (t.pnl === null) continue;
    if (!STRATEGIES.includes(t.strategy as Strategy)) continue;
    const regime: Regime = "unknown";
    const outcome: "WIN" | "LOSS" | "BREAKEVEN" = t.pnl > 0.005 ? "WIN" : t.pnl < -0.005 ? "LOSS" : "BREAKEVEN";
    const exitVal = t.price * t.quantity;
    const entryVal = exitVal - t.pnl;
    const pnlPct = entryVal > 0 ? (t.pnl / entryVal) * 100 : 0;

    const ex = await db.select().from(strategyMemoryTable).where(
      and(
        eq(strategyMemoryTable.strategy, t.strategy),
        eq(strategyMemoryTable.symbol, t.symbol),
        eq(strategyMemoryTable.regime, regime),
        eq(strategyMemoryTable.mode, mode),
      )
    ).limit(1);
    if (ex.length === 0) {
      await db.insert(strategyMemoryTable).values({
        strategy: t.strategy, symbol: t.symbol, regime, mode,
        wins: outcome === "WIN" ? 1 : 0,
        losses: outcome === "LOSS" ? 1 : 0,
        totalPnl: t.pnl,
        totalPnlPct: pnlPct,
        sampleCount: 1,
        bestPnlPct: pnlPct,
        worstPnlPct: pnlPct,
      });
    } else {
      const r = ex[0];
      await db.update(strategyMemoryTable).set({
        wins: r.wins + (outcome === "WIN" ? 1 : 0),
        losses: r.losses + (outcome === "LOSS" ? 1 : 0),
        totalPnl: r.totalPnl + t.pnl,
        totalPnlPct: r.totalPnlPct + pnlPct,
        sampleCount: r.sampleCount + 1,
        bestPnlPct: Math.max(r.bestPnlPct, pnlPct),
        worstPnlPct: Math.min(r.worstPnlPct, pnlPct),
        lastUpdated: new Date(),
      }).where(eq(strategyMemoryTable.id, r.id));
    }
    count++;
  }
  return count;
}

export { STRATEGIES };
