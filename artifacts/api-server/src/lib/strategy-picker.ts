import { db, tradesTable } from "@workspace/db";
import { eq, and, ne, isNotNull } from "drizzle-orm";

const STRATEGIES = ["momentum", "mean_reversion", "trend_following", "breakout"] as const;
const FALLBACK = "trend_following";

export async function pickBestStrategy(mode: "live" | "paper"): Promise<string> {
  const trades = await db.select().from(tradesTable).where(
    and(eq(tradesTable.mode, mode), ne(tradesTable.action, "HOLD"), isNotNull(tradesTable.pnl))
  );
  if (trades.length === 0) return FALLBACK;

  const stats = new Map<string, { pnl: number; n: number }>();
  for (const t of trades) {
    const s = STRATEGIES.includes(t.strategy as typeof STRATEGIES[number]) ? t.strategy : null;
    if (!s) continue;
    const cur = stats.get(s) ?? { pnl: 0, n: 0 };
    cur.pnl += t.pnl ?? 0;
    cur.n += 1;
    stats.set(s, cur);
  }
  if (stats.size === 0) return FALLBACK;

  let best = FALLBACK;
  let bestPnl = -Infinity;
  for (const [s, { pnl }] of stats.entries()) {
    if (pnl > bestPnl) { bestPnl = pnl; best = s; }
  }
  return best;
}

export async function resolveStrategy(
  configured: string | undefined,
  mode: "live" | "paper",
): Promise<{ strategy: string; autoNote: string | null }> {
  const s = configured || "momentum";
  if (s !== "auto") return { strategy: s, autoNote: null };
  const picked = await pickBestStrategy(mode);
  return { strategy: picked, autoNote: `[AUTO] selected "${picked}" based on best historical PnL across ${mode} trades` };
}
