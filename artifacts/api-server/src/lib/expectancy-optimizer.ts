import { db, tradeOutcomesTable } from "@workspace/db";
import { desc } from "drizzle-orm";

const TP_GRID = [1, 1.25, 1.5, 1.75, 2, 2.25, 2.5, 3];
const SL_GRID = [0.5, 0.7, 0.8, 1.0, 1.25, 1.5, 2.0];

export interface ExpectancyResult {
  bestTp: number;
  bestSl: number;
  bestExpectancy: number;
  baselineExpectancy: number;
  samples: number;
  grid: { tp: number; sl: number; expectancy: number; winRate: number }[];
}

/**
 * Replay the last N closed trades against a TP×SL grid to find the combo that
 * would have maximised expectancy. Uses MFE/MAE as a proxy for what would have
 * happened — if MFE >= TP, count as win at TP; if MAE <= -SL, count as loss at -SL;
 * otherwise use realised pnl%.
 */
export async function computeBestExpectancy(lookback = 200): Promise<ExpectancyResult> {
  const rows = await db.select().from(tradeOutcomesTable)
    .orderBy(desc(tradeOutcomesTable.closedAt))
    .limit(lookback);

  if (rows.length === 0) {
    return { bestTp: 2, bestSl: 1, bestExpectancy: 0, baselineExpectancy: 0, samples: 0, grid: [] };
  }

  const grid: ExpectancyResult["grid"] = [];
  let bestExp = -Infinity;
  let bestTp = TP_GRID[0];
  let bestSl = SL_GRID[0];

  for (const tp of TP_GRID) {
    for (const sl of SL_GRID) {
      let totalPct = 0; let winsCount = 0; let lossesCount = 0;
      let avgWin = 0; let avgLoss = 0;
      for (const r of rows) {
        // Decide hypothetical outcome under (tp, sl).
        // MAE first — if it would have stopped us out before MFE, it's a loss.
        const wouldStop = r.maePercent <= -sl;
        const wouldTp = r.mfePercent >= tp;
        let outPct: number;
        if (wouldStop && wouldTp) outPct = -sl;       // assume worst-case order
        else if (wouldStop) outPct = -sl;
        else if (wouldTp) outPct = tp;
        else outPct = r.pnlPercent;
        totalPct += outPct;
        if (outPct > 0) { winsCount++; avgWin += outPct; }
        else if (outPct < 0) { lossesCount++; avgLoss += outPct; }
      }
      const winRate = rows.length > 0 ? winsCount / rows.length : 0;
      avgWin = winsCount > 0 ? avgWin / winsCount : 0;
      avgLoss = lossesCount > 0 ? avgLoss / lossesCount : 0;
      const expectancy = (winRate * avgWin) + ((1 - winRate) * avgLoss);
      grid.push({ tp, sl, expectancy: Math.round(expectancy * 1000) / 1000, winRate: Math.round(winRate * 1000) / 1000 });
      if (expectancy > bestExp) { bestExp = expectancy; bestTp = tp; bestSl = sl; }
    }
  }

  // Baseline = realised expectancy with no overrides
  const realisedWins = rows.filter(r => r.pnl > 0);
  const realisedLosses = rows.filter(r => r.pnl < 0);
  const realisedWinRate = rows.length > 0 ? realisedWins.length / rows.length : 0;
  const realisedAvgWin = realisedWins.length > 0 ? realisedWins.reduce((s, r) => s + r.pnlPercent, 0) / realisedWins.length : 0;
  const realisedAvgLoss = realisedLosses.length > 0 ? realisedLosses.reduce((s, r) => s + r.pnlPercent, 0) / realisedLosses.length : 0;
  const baseline = (realisedWinRate * realisedAvgWin) + ((1 - realisedWinRate) * realisedAvgLoss);

  return {
    bestTp, bestSl,
    bestExpectancy: Math.round(bestExp * 1000) / 1000,
    baselineExpectancy: Math.round(baseline * 1000) / 1000,
    samples: rows.length,
    grid,
  };
}
