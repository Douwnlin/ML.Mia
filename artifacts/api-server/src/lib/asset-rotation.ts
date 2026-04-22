import { db, tradesTable, tradeLessonsTable, agentConfigTable } from "@workspace/db";
import { eq, and, desc, sql } from "drizzle-orm";
import { logger } from "./logger.js";
import { recordParamChange } from "./learning-control.js";

export type Mode = "live" | "paper";

export interface AssetStat {
  symbol: string;
  trades: number;
  wins: number;
  winRate: number;
  meanPnl: number;
  sumPnl: number;
  lossStreak: number;
  drawdownPct: number;
  rawScore: number;
  score: number;
  active: boolean;
  exploration: boolean;
}

export interface RotationSnapshot {
  mode: Mode;
  enabled: boolean;
  generatedAt: number;
  active: string[];
  exploration: string | null;
  disabled: { symbol: string; until: number; reason: string }[];
  stats: AssetStat[];
  config: {
    maxActive: number;
    coreSlots: number;
    intervalSec: number;
    cooldownSec: number;
    lossStreakThreshold: number;
    drawdownPctThreshold: number;
    stickyBonus: number;
    lookbackTrades: number;
  };
}

interface CacheEntry {
  snapshot: RotationSnapshot;
  refreshedAt: number;
  disabled: Map<string, { until: number; reason: string }>;
  activeSet: Set<string>;
  // After a cooldown expires we keep the timestamp of when it expired so
  // the next cycle can require *fresh* losing evidence (a new SELL after
  // that time) before re-disabling. Prevents the "expire → immediately
  // re-disable on the same stale history" flapping that floods the audit
  // log and keeps the watchlist starved.
  lastDisabledUntil: Map<string, number>;
}

const cache: Record<Mode, CacheEntry | null> = { live: null, paper: null };

function clamp(n: number, lo: number, hi: number): number {
  return Math.min(hi, Math.max(lo, n));
}

async function loadConfig() {
  const rows = await db.select().from(agentConfigTable).limit(1);
  return rows[0];
}

async function fetchSymbolStats(
  mode: Mode,
  symbol: string,
  lookback: number,
): Promise<{ wins: number; trades: number; sumPnl: number; pnls: number[]; lastTradeAt: number }> {
  // Primary source: SELL rows in trades table.
  const rows = await db
    .select({ pnl: tradesTable.pnl, ts: tradesTable.timestamp })
    .from(tradesTable)
    .where(and(eq(tradesTable.symbol, symbol), eq(tradesTable.mode, mode), eq(tradesTable.action, "SELL")))
    .orderBy(desc(tradesTable.timestamp))
    .limit(lookback);
  let pnls = rows.map((r) => r.pnl ?? 0);
  let lastTradeAt = rows.length ? new Date(rows[0].ts as unknown as string).getTime() : 0;
  // Fallback / supplement: trade_lessons captures every closed outcome and is
  // populated even when the trades table was reset (e.g. paper account wipe).
  if (pnls.length < lookback) {
    const need = lookback - pnls.length;
    const lessons = await db
      .select({ pnl: tradeLessonsTable.pnl, ts: tradeLessonsTable.createdAt })
      .from(tradeLessonsTable)
      .where(and(eq(tradeLessonsTable.symbol, symbol), eq(tradeLessonsTable.mode, mode)))
      .orderBy(desc(tradeLessonsTable.createdAt))
      .limit(need);
    pnls = pnls.concat(lessons.map((l) => l.pnl ?? 0));
    if (lessons.length) {
      const ts = new Date(lessons[0].ts as unknown as string).getTime();
      if (ts > lastTradeAt) lastTradeAt = ts;
    }
  }
  let wins = 0;
  let sum = 0;
  for (const p of pnls) {
    if (p > 0) wins++;
    sum += p;
  }
  return { wins, trades: pnls.length, sumPnl: sum, pnls, lastTradeAt };
}

function computeLossStreak(pnls: number[]): number {
  // pnls ordered newest-first
  let streak = 0;
  for (const p of pnls) {
    if (p < 0) streak++;
    else break;
  }
  return streak;
}

function computeDrawdownPct(pnls: number[]): number {
  // Peak-to-trough on cumulative pnl walked oldest → newest, expressed as a
  // percent of total gross flow (sum of |pnl|). Using gross flow as the
  // denominator keeps the metric naturally bounded in [0, 100]: the previous
  // formula divided by `max(1, |peak|)`, which exploded to 100%+ whenever the
  // peak was tiny — that's why nearly every symbol was tripping the threshold.
  if (pnls.length === 0) return 0;
  const ordered = [...pnls].reverse();
  let cum = 0;
  let peak = 0;
  let maxDd = 0;
  let gross = 0;
  for (const p of ordered) {
    cum += p;
    if (cum > peak) peak = cum;
    const dd = peak - cum;
    if (dd > maxDd) maxDd = dd;
    gross += Math.abs(p);
  }
  const denom = Math.max(1, gross);
  return Math.min(100, (maxDd / denom) * 100);
}

export async function refreshSnapshot(
  mode: Mode,
  universe: string[],
  opts: { updateCache?: boolean } = {},
): Promise<RotationSnapshot> {
  const updateCache = opts.updateCache !== false;
  const config = await loadConfig();
  const enabled = !!config?.assetRotationEnabled;
  // The "active" set is what's allowed to BUY. It must never be smaller than
  // the user's simultaneous-trade capacity (maxConcurrentTrades) or the
  // explicit selected watchlist size — otherwise rotation silently blocks
  // selected symbols even when capacity is free. Grading is preserved: we
  // still rank by score and disabled (drawdown / loss-streak) symbols are
  // still excluded; we just don't cap below user-requested capacity.
  const concurrentCap = Math.max(1, Math.min(6, config?.maxConcurrentTrades ?? 6));
  const watchlistSize = Array.from(new Set(universe.filter(Boolean))).length;
  const desiredActiveFloor = Math.max(concurrentCap, watchlistSize);
  const configuredMaxActive = clamp(config?.assetRotationMaxActive ?? 4, 1, 10);
  const maxActive = clamp(Math.max(configuredMaxActive, desiredActiveFloor), 1, 50);
  const configuredCoreSlots = clamp(config?.assetRotationCoreSlots ?? 3, 1, maxActive);
  // Core slots scale up with maxActive so the "core" still covers all
  // tradeable symbols (leaving 1 exploration slot when room exists).
  const coreSlots = Math.max(configuredCoreSlots, Math.max(1, maxActive - 1));
  const intervalSec = Math.max(60, config?.assetRotationIntervalSec ?? 900);
  const cooldownSec = Math.max(60, config?.assetRotationDisableCooldownSec ?? 1800);
  const lossStreakThreshold = Math.max(1, config?.assetRotationLossStreak ?? 3);
  const drawdownPctThreshold = Math.max(1, config?.assetRotationDrawdownPct ?? 8);
  const stickyBonus = config?.assetRotationStickyBonus ?? 0.1;
  const lookback = Math.max(5, config?.assetRotationLookbackTrades ?? 50);

  const now = Date.now();
  const prev = cache[mode];
  const previousActive = prev?.activeSet ?? new Set<string>();
  const disabled = new Map(prev?.disabled ?? []);
  const lastDisabledUntil = new Map(prev?.lastDisabledUntil ?? []);
  // Anti-flap re-disable grace window: after a cooldown expires, give the
  // symbol at least this much wall-clock time to log a fresh trade before
  // we'd consider re-disabling it on the still-stale history.
  const reDisableGraceMs = Math.max(60_000, cooldownSec * 500); // ~half the cooldown, min 1 min

  // Expire cooldowns and remember when each one ended.
  for (const [sym, entry] of disabled) {
    if (entry.until <= now) {
      lastDisabledUntil.set(sym, entry.until);
      disabled.delete(sym);
    }
  }

  // Include any currently-disabled symbols even if they've been dropped from
  // the user's current watchlist, so the per-symbol score card shows them
  // (with their cooldown badge) instead of silently hiding them.
  const symbols = Array.from(new Set([
    ...universe.filter(Boolean),
    ...Array.from(disabled.keys()),
  ]));
  const universeSet = new Set(universe.filter(Boolean));

  // Build raw stats per symbol
  const stats: AssetStat[] = [];
  for (const symbol of symbols) {
    const { wins, trades, sumPnl, pnls, lastTradeAt } = await fetchSymbolStats(mode, symbol, lookback);
    const winRate = trades > 0 ? wins / trades : 0;
    const meanPnl = trades > 0 ? sumPnl / trades : 0;
    const lossStreak = computeLossStreak(pnls);
    const drawdownPct = computeDrawdownPct(pnls);

    // Anti-flap: if this symbol's last cooldown ended recently AND no fresh
    // SELL has been recorded since then, skip re-disable. The history that
    // tripped the threshold is the same history we already cooled down on.
    const lastEndedAt = lastDisabledUntil.get(symbol) ?? 0;
    const inGrace = lastEndedAt > 0 && now - lastEndedAt < reDisableGraceMs;
    const hasFreshTrade = lastTradeAt > lastEndedAt;
    const skipReDisable = inGrace && !hasFreshTrade;

    // Apply auto-disable rules (and audit-log first-time disables this cycle).
    //
    // Two important guards prevent the "everyone disabled at the same instant"
    // failure mode where profitable symbols got killed by a single losing
    // trade after a winning streak:
    //
    //   1. MIN_TRADES_FOR_DISABLE — need a meaningful sample before any
    //      auto-disable can trigger. With ≤7 trades a single loss wildly
    //      distorts both lossStreak and drawdown%.
    //   2. Drawdown disable additionally requires the symbol to be a
    //      *net loser* (sumPnl < 0). A symbol with +18% net PnL is not
    //      "in drawdown" — it's just had normal trade-to-trade volatility
    //      and disabling it strands working capital.
    const MIN_TRADES_FOR_DISABLE = 8;
    const wasDisabled = prev?.disabled.has(symbol) ?? false;
    const enoughTrades = trades >= MIN_TRADES_FOR_DISABLE;
    const isNetLoser = sumPnl < 0;
    if (enoughTrades && lossStreak >= lossStreakThreshold && !disabled.has(symbol) && !skipReDisable) {
      const reason = `Loss streak ${lossStreak} ≥ ${lossStreakThreshold} (over ${trades} trades)`;
      disabled.set(symbol, { until: now + cooldownSec * 1000, reason });
      if (!wasDisabled) {
        void recordParamChange({
          scope: "asset-rotation",
          paramKey: `disabled:${mode}:${symbol}`,
          oldValue: { active: true },
          newValue: { active: false, until: now + cooldownSec * 1000 },
          reason,
          metadata: { mode, symbol, lossStreak, trades, cooldownSec },
        });
      }
    }
    if (
      enoughTrades &&
      isNetLoser &&
      drawdownPct >= drawdownPctThreshold &&
      !disabled.has(symbol) &&
      !skipReDisable
    ) {
      const reason = `Drawdown ${drawdownPct.toFixed(1)}% ≥ ${drawdownPctThreshold}% on net-losing symbol (${sumPnl.toFixed(2)} over ${trades} trades)`;
      disabled.set(symbol, { until: now + cooldownSec * 2 * 1000, reason });
      if (!wasDisabled) {
        void recordParamChange({
          scope: "asset-rotation",
          paramKey: `disabled:${mode}:${symbol}`,
          oldValue: { active: true },
          newValue: { active: false, until: now + cooldownSec * 2 * 1000 },
          reason,
          metadata: { mode, symbol, drawdownPct, sumPnl, trades, cooldownSec: cooldownSec * 2 },
        });
      }
    }

    // Raw score: performance - drawdown penalty - loss streak penalty + sticky
    const perf = winRate * 0.6 + Math.tanh(meanPnl / 5) * 0.4;
    const ddPenalty = Math.min(1, drawdownPct / 20) * 0.5;
    const lossPenalty = Math.min(1, lossStreak / 5) * 0.4;
    const sticky = previousActive.has(symbol) ? stickyBonus : 0;
    const rawScore = perf - ddPenalty - lossPenalty + sticky;

    stats.push({
      symbol, trades, wins, winRate, meanPnl, sumPnl,
      lossStreak, drawdownPct,
      rawScore, score: 0, active: false, exploration: false,
    });
  }

  // Min-max normalize to [0,1]
  const minScore = stats.length ? Math.min(...stats.map((s) => s.rawScore)) : 0;
  const maxScore = stats.length ? Math.max(...stats.map((s) => s.rawScore)) : 1;
  const range = maxScore - minScore;
  for (const s of stats) {
    s.score = range > 1e-9 ? (s.rawScore - minScore) / range : 0.5;
  }

  // Selection: top (coreSlots) eligible by score, plus 1 exploration from rest
  const eligible = stats.filter((s) => !disabled.has(s.symbol));
  const sorted = [...eligible].sort((a, b) => b.score - a.score);
  const coreCount = Math.max(1, Math.min(coreSlots, maxActive - 1));
  const core = sorted.slice(0, coreCount);
  const rest = sorted.slice(coreCount);

  // Exploration: prefer fewer trades among non-core eligible (favours new/inactive)
  const explorationCandidates = [...rest].sort((a, b) => a.trades - b.trades);
  const exploration = explorationCandidates[0] ?? null;

  for (const s of core) s.active = true;
  if (exploration) {
    exploration.active = true;
    exploration.exploration = true;
  }

  // Fallback: if nothing active but we have ELIGIBLE (non-disabled) symbols,
  // pick top 1 by raw score. We must NEVER re-activate a disabled symbol via
  // fallback — disabled means drawdown/loss-streak cooldown is in effect.
  let activeSyms = stats.filter((s) => s.active).map((s) => s.symbol);
  if (activeSyms.length === 0 && eligible.length > 0) {
    const fallback = [...eligible].sort((a, b) => b.rawScore - a.rawScore)[0];
    fallback.active = true;
    activeSyms = [fallback.symbol];
  }

  const snapshot: RotationSnapshot = {
    mode, enabled, generatedAt: now,
    active: activeSyms,
    exploration: exploration?.symbol ?? null,
    disabled: Array.from(disabled.entries()).map(([symbol, e]) => ({
      symbol, until: e.until, reason: e.reason,
    })),
    stats,
    config: {
      maxActive, coreSlots, intervalSec, cooldownSec,
      lossStreakThreshold, drawdownPctThreshold, stickyBonus, lookbackTrades: lookback,
    },
  };

  if (updateCache) {
    cache[mode] = {
      snapshot, refreshedAt: now,
      disabled,
      activeSet: new Set(activeSyms),
      lastDisabledUntil,
    };
    logger.info({ mode, active: activeSyms, exploration: snapshot.exploration }, "asset-rotation snapshot refreshed");
  }
  return snapshot;
}

export async function maybeRefresh(mode: Mode, universe: string[]): Promise<RotationSnapshot | null> {
  const config = await loadConfig();
  if (!config?.assetRotationEnabled) {
    cache[mode] = null;
    return null;
  }
  const intervalMs = Math.max(60, config.assetRotationIntervalSec ?? 900) * 1000;
  const prev = cache[mode];
  if (prev && Date.now() - prev.refreshedAt < intervalMs) return prev.snapshot;
  return refreshSnapshot(mode, universe);
}

/**
 * Triggered after every closed trade. If the symbol's recent pnl pattern looks
 * bad (loss streak ≥ 2, or last N closes net-negative), force an immediate
 * rotation refresh — bypassing the normal interval throttle — so MIA can drop
 * a bleeding asset without waiting for the 15-minute cycle.
 */
const earlyRefreshCooldownMs = 30_000; // never trigger more than 1 early refresh per 30s per mode
const lastEarlyRefresh: Record<Mode, number> = { live: 0, paper: 0 };
export async function maybeTriggerEarlyRotation(
  mode: Mode,
  symbol: string,
  pnl: number,
  universe: string[],
): Promise<boolean> {
  const config = await loadConfig();
  if (!config?.assetRotationEnabled) return false;
  // Only react to losses — wins should never kick a symbol out.
  if (pnl >= -0.005) return false;
  // Throttle so a flurry of closes doesn't hammer the DB.
  const now = Date.now();
  if (now - (lastEarlyRefresh[mode] ?? 0) < earlyRefreshCooldownMs) return false;
  // Quick check: is there a losing pattern on this symbol?
  const lookback = Math.max(5, config.assetRotationLookbackTrades ?? 50);
  const { pnls } = await fetchSymbolStats(mode, symbol, Math.min(lookback, 10));
  if (pnls.length < 2) return false;
  const lossStreak = computeLossStreak(pnls);
  const recentSum = pnls.slice(0, 5).reduce((a, b) => a + b, 0);
  const losingPattern = lossStreak >= 2 || recentSum < 0;
  if (!losingPattern) return false;
  lastEarlyRefresh[mode] = now;
  logger.info({ mode, symbol, pnl, lossStreak, recentSum }, "asset-rotation early refresh triggered by losing pattern");
  await refreshSnapshot(mode, universe);
  // If auto-swap is on, immediately try to replace any newly-disabled symbols
  // in the user's selected watchlist with better candidates from the broader
  // universe (mirror of the periodic sweep path). Symmetric for paper + live.
  try {
    const cfg = await loadConfig();
    if (cfg?.assetRotationAutoSwap) {
      const selected = mode === "live"
        ? ((cfg.selectedSymbolsLive as string[] | undefined) ?? [])
        : ((cfg.selectedSymbolsPaper as string[] | undefined) ?? []);
      if (selected.length > 0) {
        await autoSwapWatchlist(mode, selected, universe, 6);
      }
    }
  } catch (e) {
    logger.warn({ err: e, mode }, "early auto-swap failed");
  }
  return true;
}

export async function rotationAllowsEntry(mode: Mode, symbol: string): Promise<boolean> {
  const config = await loadConfig();
  if (!config?.assetRotationEnabled) return true;
  const entry = cache[mode];
  if (!entry) return true; // not yet refreshed → permissive
  return entry.activeSet.has(symbol);
}

/**
 * Count how many of the given symbols are currently eligible to BUY under the
 * rotation gate. Used as the equal-weight divisor so that when some symbols
 * are on cooldown, the remaining ones get the *full* per-slot budget instead
 * of leaving capital idle. Falls back to `symbols.length` when rotation is
 * disabled or the snapshot hasn't been built yet (permissive).
 */
export async function countEligible(mode: Mode, symbols: string[]): Promise<number> {
  const config = await loadConfig();
  if (!config?.assetRotationEnabled) return Math.max(1, symbols.length);
  const entry = cache[mode];
  if (!entry) return Math.max(1, symbols.length);
  let n = 0;
  for (const s of symbols) if (entry.activeSet.has(s)) n++;
  return Math.max(1, n);
}

/**
 * Manually clear all cooldown-disabled symbols for a mode (operator override).
 * Logs the bulk-clear in param history for audit. Returns the count cleared.
 */
export async function clearDisabled(mode: Mode): Promise<{ cleared: string[] }> {
  const entry = cache[mode];
  const cleared = entry ? Array.from(entry.disabled.keys()) : [];
  if (entry) entry.disabled.clear();
  // Force a fresh snapshot so the UI / BUY-gate sees the cleared state
  // immediately (next refresh will re-evaluate from raw stats — symbols that
  // STILL trip the loss-streak / drawdown rules will get re-disabled, which is
  // correct: this is a manual reset, not a rule change).
  if (cleared.length > 0) {
    void recordParamChange({
      scope: "asset-rotation",
      paramKey: `disabled-clear:${mode}`,
      oldValue: { disabled: cleared },
      newValue: { disabled: [] },
      reason: `Operator manual reset: cleared ${cleared.length} cooldown(s)`,
      metadata: { mode, cleared },
    });
    logger.info({ mode, cleared }, "asset-rotation cooldowns manually cleared");
  }
  return { cleared };
}

export function getSnapshot(mode: Mode): RotationSnapshot | null {
  return cache[mode]?.snapshot ?? null;
}

/**
 * Auto-swap watchlist: if rotation is enabled AND auto-swap is on, drop any
 * symbols in the user's current selection that have been disabled by rotation
 * (loss-streak / drawdown), and fill the open slots with the best-scored
 * candidates from the broader universe. Persists the new selection to the
 * agent config (per-mode column), kicks off a graceful close on the dropped
 * symbols, and refreshes the BUY-gate cache for the new watchlist.
 *
 * This works symmetrically for paper (sim) and live — the caller passes the
 * mode explicitly.
 */
export async function autoSwapWatchlist(
  mode: Mode,
  currentSelection: string[],
  universe: string[],
  maxSelected: number,
): Promise<{
  updated: boolean;
  newSelection: string[];
  dropped: string[];
  added: string[];
  reason?: string;
}> {
  const config = await loadConfig();
  if (!config?.assetRotationEnabled || !config?.assetRotationAutoSwap) {
    return { updated: false, newSelection: currentSelection, dropped: [], added: [] };
  }
  const cleanedUniverse = Array.from(new Set(universe.filter(Boolean)));
  // Score the entire universe without poisoning the BUY-gate cache (scoped to selection).
  const snap = await refreshSnapshot(mode, cleanedUniverse, { updateCache: false });
  const disabled = new Set(snap.disabled.map((d) => d.symbol));
  const survivors = currentSelection.filter((s) => !disabled.has(s));
  // Target = the user's intended watchlist size. The legacy `selectedSymbols`
  // column captures the user's last manual selection (auto-swap only writes to
  // the per-mode columns, never to the legacy mirror), so its length is the
  // best signal for "how many slots did the user actually ask for". We also
  // take the max with the current per-mode list and clamp to maxSelected so
  // the watchlist always tries to refill back up to the original size after
  // cooldowns expire — the previous version capped target at the current
  // (already-shrunken) length, which permanently froze the watchlist at e.g.
  // 2/6 once 4 symbols had been dropped.
  const userIntent = ((config.selectedSymbols as string[] | undefined) ?? []).length;
  const target = Math.min(maxSelected, Math.max(currentSelection.length, userIntent, 1));
  const slotsToFill = target - survivors.length;
  if (slotsToFill <= 0) {
    return { updated: false, newSelection: currentSelection, dropped: [], added: [] };
  }
  const survivorSet = new Set(survivors);
  const candidates = snap.stats
    .filter((s) => !disabled.has(s.symbol) && !survivorSet.has(s.symbol))
    .sort((a, b) => b.score - a.score)
    .slice(0, slotsToFill)
    .map((s) => s.symbol);
  // Drop disabled symbols from the watchlist even when no replacements are
  // available — leaving a known-bad symbol in the pool defeats the purpose.
  const newSelection = [...survivors, ...candidates];
  const dropped = currentSelection.filter((s) => !newSelection.includes(s));
  const added = newSelection.filter((s) => !currentSelection.includes(s));
  if (dropped.length === 0 && added.length === 0) {
    return { updated: false, newSelection: currentSelection, dropped: [], added: [] };
  }

  // Conflict-safe write: re-read the latest config row and merge our swap on
  // top of whatever the user (or another sweep) wrote in the meantime, so a
  // concurrent manual selection edit isn't clobbered. We only remove the
  // symbols we explicitly dropped, and only add candidates that aren't
  // already present.
  const fresh = (await db.select().from(agentConfigTable).limit(1))[0];
  if (!fresh) {
    return { updated: false, newSelection: currentSelection, dropped: [], added: [] };
  }
  const liveNow = (fresh.selectedSymbolsLive as string[] | undefined) ?? [];
  const paperNow = (fresh.selectedSymbolsPaper as string[] | undefined) ?? [];
  const latest = mode === "live" ? liveNow : paperNow;
  const droppedSet = new Set(dropped);
  const merged = latest.filter((s) => !droppedSet.has(s));
  for (const a of added) if (!merged.includes(a) && merged.length < maxSelected) merged.push(a);

  const setVals: Record<string, unknown> = { updatedAt: new Date() };
  if (mode === "live") setVals.selectedSymbolsLive = merged;
  else setVals.selectedSymbolsPaper = merged;
  await db
    .update(agentConfigTable)
    .set(setVals)
    .where(eq(agentConfigTable.id, fresh.id));

  // Refresh the BUY-gate cache for the merged watchlist.
  await refreshSnapshot(mode, merged);

  // Gracefully close any open positions on dropped symbols (3-phase exit).
  if (dropped.length > 0) {
    try {
      const { startGracefulCloseSymbols } = await import("./graceful-shutdown.js");
      startGracefulCloseSymbols(mode, dropped);
    } catch (e) {
      logger.warn({ err: e, mode, dropped }, "auto-swap graceful close failed");
    }
  }

  const reason = `Auto-swap (${mode}): dropped ${dropped.join(",") || "(none)"}, added ${added.join(",") || "(none)"}`;
  void recordParamChange({
    scope: "asset-rotation",
    paramKey: `auto-swap:${mode}`,
    oldValue: { selection: latest },
    newValue: { selection: merged },
    reason,
    metadata: { mode, dropped, added },
  });
  logger.info({ mode, dropped, added, newSelection: merged }, "asset-rotation auto-swap applied");
  return { updated: true, newSelection: merged, dropped, added, reason };
}
