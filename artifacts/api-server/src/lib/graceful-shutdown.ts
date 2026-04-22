import { db, agentConfigTable, positionsTable, tradesTable, securedEarningsTable } from "@workspace/db";
import { and, eq } from "drizzle-orm";
import { getCurrentPrice, getLatestIndicators } from "./trading-engine.js";
import { detectRegime, recordOutcome, coerceRegime } from "./self-learning.js";
import { logger } from "./logger.js";
import { snapshotToIndicators } from "./pwin-model.js";

const TP_WAIT_MS = 2 * 60 * 1000;
const EXIT_WINDOW_MS = 60 * 1000;
const POLL_MS = 2000;
const BEST_TOLERANCE_PCT = 0.05;
/**
 * Take-profit threshold used *only* during the graceful-shutdown TP-wait
 * countdown. We deliberately drop it to 0.1% so positions exit in the green
 * as soon as they tick above break-even. The configured TP in
 * `agentConfigTable` is never modified, so normal trading reverts to the
 * user's setting automatically once shutdown completes.
 */
const SHUTDOWN_TP_PCT = 0.1;

type Mode = "live" | "paper";

export type ShutdownPhase = "idle" | "waiting-tp" | "exit-window" | "force-close" | "complete";

interface ShutdownState {
  inProgress: boolean;
  startedAt: number | null;
  phase: ShutdownPhase;
  phaseEndsAt: number | null;
  symbolsRemaining: number;
  targetSymbols: string[];
  closedSymbols: string[];
  scope: "all" | "subset";
}

function emptyState(): ShutdownState {
  return {
    inProgress: false,
    startedAt: null,
    phase: "idle",
    phaseEndsAt: null,
    symbolsRemaining: 0,
    targetSymbols: [],
    closedSymbols: [],
    scope: "all",
  };
}

const state: Record<Mode, ShutdownState> = {
  live: emptyState(),
  paper: emptyState(),
};

export function getShutdownState(mode: Mode): ShutdownState {
  return { ...state[mode] };
}

const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));

async function closePosition(
  mode: Mode,
  pos: typeof positionsTable.$inferSelect,
  price: number,
  strategy: string,
  reason: string,
) {
  const pnl = Math.round((price - pos.avgCost) * pos.quantity * 100) / 100;
  await db.delete(positionsTable).where(and(eq(positionsTable.symbol, pos.symbol), eq(positionsTable.mode, mode)));

  const tagged = mode === "paper" ? "[PAPER] " + reason : reason;
  const [trade] = await db
    .insert(tradesTable)
    .values({
      symbol: pos.symbol,
      action: "SELL",
      quantity: pos.quantity,
      price,
      confidence: 1,
      pnl,
      strategy,
      reasoning: tagged,
      mode,
    })
    .returning();

  if (pnl > 0 && trade) {
    await db.insert(securedEarningsTable).values({
      mode,
      amount: pnl,
      symbol: pos.symbol,
      source: "graceful-shutdown",
      tradeId: trade.id,
    });
  }

  try {
    const ind = getLatestIndicators(pos.symbol);
    const regime = detectRegime(ind, price);
    const holdSeconds = Math.max(0, Math.floor((Date.now() - new Date(pos.openedAt).getTime()) / 1000));
    await recordOutcome({
      symbol: pos.symbol,
      strategy: pos.entryStrategy ?? strategy,
      mode,
      entryPrice: pos.avgCost,
      exitPrice: price,
      quantity: pos.quantity,
      pnl,
      regime: coerceRegime(pos.regimeAtEntry ?? regime),
      indicators: snapshotToIndicators(pos.entrySnapshot ?? null, ind),
      holdSeconds,
    });
  } catch (e) {
    logger.warn({ err: e }, "recordOutcome failed in graceful shutdown");
  }

  try {
    const { recordTradeOutcome } = await import("./exit-outcomes.js");
    const ind2 = getLatestIndicators(pos.symbol);
    const regime2 = detectRegime(ind2, price);
    await recordTradeOutcome({
      symbol: pos.symbol, mode,
      entryPrice: pos.avgCost, exitPrice: price, quantity: pos.quantity,
      openedAt: pos.openedAt,
      mfePrice: pos.mfePrice, maePrice: pos.maePrice,
      regime: pos.regimeAtEntry ?? regime2,
      tradeGrade: pos.tradeGrade ?? null,
      exitReason: "graceful-shutdown",
    });
  } catch (e) {
    logger.warn({ err: e }, "recordTradeOutcome failed in graceful shutdown");
  }

  state[mode].closedSymbols.push(pos.symbol);
  logger.info({ mode, symbol: pos.symbol, pnl, reason }, "Graceful shutdown closed position");
}

async function listOpen(mode: Mode, filter?: Set<string>) {
  const positions = await db.select().from(positionsTable).where(eq(positionsTable.mode, mode));
  return positions.filter((p) => p.avgCost > 0 && p.quantity > 0 && (!filter || filter.has(p.symbol)));
}

async function runShutdown(mode: Mode, symbolFilter?: Set<string>) {
  const configs = await db.select().from(agentConfigTable).limit(1);
  const config = configs[0];
  const strategy = config?.strategy || "momentum";
  // Use a low 0.1% TP target during the shutdown countdown only; the stored
  // config TP is left untouched so it reverts automatically afterwards.
  const tpPct: number | null = SHUTDOWN_TP_PCT;

  // Phase 1: wait up to 2 minutes for take-profit on each position
  state[mode].phase = "waiting-tp";
  const phase1End = Date.now() + TP_WAIT_MS;
  state[mode].phaseEndsAt = phase1End;
  while (Date.now() < phase1End) {
    const positions = await listOpen(mode, symbolFilter);
    state[mode].symbolsRemaining = positions.length;
    if (positions.length === 0) {
      state[mode].phase = "complete";
      return;
    }
    if (tpPct !== null) {
      for (const pos of positions) {
        const price = getCurrentPrice(pos.symbol);
        const pnlPct = ((price - pos.avgCost) / pos.avgCost) * 100;
        if (pnlPct >= tpPct) {
          await closePosition(
            mode,
            pos,
            price,
            strategy,
            `Graceful shutdown TP-close: PnL ${pnlPct.toFixed(2)}% ≥ shutdown target ${tpPct}%`,
          );
        }
      }
    }
    await sleep(POLL_MS);
  }

  // Phase 2: 1-minute exit window — sell at the best (closest-to-zero) price seen
  state[mode].phase = "exit-window";
  state[mode].phaseEndsAt = Date.now() + EXIT_WINDOW_MS;
  const bestPnlPct = new Map<string, number>();
  {
    const positions = await listOpen(mode, symbolFilter);
    for (const pos of positions) {
      const price = getCurrentPrice(pos.symbol);
      bestPnlPct.set(pos.symbol, ((price - pos.avgCost) / pos.avgCost) * 100);
    }
    state[mode].symbolsRemaining = positions.length;
  }

  const phase2End = Date.now() + EXIT_WINDOW_MS;
  while (Date.now() < phase2End) {
    const remaining = await listOpen(mode, symbolFilter);
    state[mode].symbolsRemaining = remaining.length;
    if (remaining.length === 0) {
      state[mode].phase = "complete";
      return;
    }
    for (const pos of remaining) {
      const price = getCurrentPrice(pos.symbol);
      const pnlPct = ((price - pos.avgCost) / pos.avgCost) * 100;
      const prev = bestPnlPct.get(pos.symbol) ?? pnlPct;
      const best = Math.max(prev, pnlPct);
      bestPnlPct.set(pos.symbol, best);
      if (pnlPct >= best - BEST_TOLERANCE_PCT) {
        await closePosition(
          mode,
          pos,
          price,
          strategy,
          `Graceful shutdown exit-window close at best price: PnL ${pnlPct.toFixed(2)}% (window best ${best.toFixed(2)}%)`,
        );
      }
    }
    await sleep(POLL_MS);
  }

  // Phase 3: force-close anything still open at market
  state[mode].phase = "force-close";
  state[mode].phaseEndsAt = null;
  const stillOpen = await listOpen(mode, symbolFilter);
  state[mode].symbolsRemaining = stillOpen.length;
  for (const pos of stillOpen) {
    const price = getCurrentPrice(pos.symbol);
    const pnlPct = ((price - pos.avgCost) / pos.avgCost) * 100;
    await closePosition(
      mode,
      pos,
      price,
      strategy,
      `Graceful shutdown forced market close after exit window: PnL ${pnlPct.toFixed(2)}%`,
    );
  }
  state[mode].symbolsRemaining = 0;
  state[mode].phase = "complete";
  state[mode].phaseEndsAt = null;
}

export function startGracefulShutdown(mode: Mode): { started: boolean; alreadyRunning: boolean } {
  return start(mode, undefined);
}

/**
 * Run the same 3-phase graceful close used by stop-agent, but only for the
 * given symbols. Used when the watchlist changes so dropped assets exit via
 * TP-wait → exit-window → force-close instead of an instant market dump.
 */
export function startGracefulCloseSymbols(
  mode: Mode,
  symbols: string[],
): { started: boolean; alreadyRunning: boolean; symbols: string[] } {
  const filter = new Set(symbols);
  const r = start(mode, filter);
  return { ...r, symbols };
}

function start(mode: Mode, filter: Set<string> | undefined): { started: boolean; alreadyRunning: boolean } {
  if (state[mode].inProgress) {
    return { started: false, alreadyRunning: true };
  }
  state[mode] = {
    inProgress: true,
    startedAt: Date.now(),
    phase: "waiting-tp",
    phaseEndsAt: Date.now() + TP_WAIT_MS,
    symbolsRemaining: filter?.size ?? 0,
    targetSymbols: filter ? [...filter] : [],
    closedSymbols: [],
    scope: filter ? "subset" : "all",
  };
  // Fire-and-forget; results are observable via getShutdownState and trade history
  void (async () => {
    try {
      await runShutdown(mode, filter);
    } catch (err) {
      logger.error({ err, mode }, "Graceful shutdown failed");
    } finally {
      state[mode].inProgress = false;
      if (state[mode].phase !== "complete") state[mode].phase = "complete";
    }
  })();
  return { started: true, alreadyRunning: false };
}
