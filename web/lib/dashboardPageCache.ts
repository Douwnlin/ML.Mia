import type { CandlestickData } from "lightweight-charts";

import type { AccountData, LatestDecisionPayload } from "@/components/FundControls";
import type { DecisionMarker, PortfolioData, TradeMarker } from "@/components/widgets";

/** Empty portfolio for instant first paint before API or cache. */
export const EMPTY_PORTFOLIO: PortfolioData = { equity: [], trades: [], pnl: 0 };

export type HomeLikeCacheSnapshot = {
  data?: PortfolioData;
  candles?: CandlestickData[];
  markers?: TradeMarker[];
  decisionMarkers?: DecisionMarker[];
  account?: AccountData | null;
  livePrice?: number | null;
  /** Sim page cache uses this instead of livePrice */
  simPrice?: number | null;
  /** Active Coinbase pair (e.g. BTC-USD) */
  chartSymbol?: string;
  /** Up to 5 symbols synced with POST /set-asset */
  selectedAssets?: string[];
  /** Chart / execution candles: 1m, 5m, 15m, auto */
  chartTimeframe?: string;
  /** GET /decision — brain explainer (per active chart symbol when provided). */
  latestDecision?: LatestDecisionPayload | null;
};

export function parseHomeLikeCache(raw: string | null): HomeLikeCacheSnapshot | null {
  if (!raw) {
    return null;
  }
  try {
    return JSON.parse(raw) as HomeLikeCacheSnapshot;
  } catch {
    return null;
  }
}

/** After deposit/withdraw, keep cached snapshot in sync so reload/offline views match. */
export function mergeAccountIntoDashboardCache(cacheKey: string, account: AccountData): void {
  if (typeof window === "undefined") {
    return;
  }
  try {
    const raw = localStorage.getItem(cacheKey);
    if (!raw) {
      return;
    }
    const snap = JSON.parse(raw) as HomeLikeCacheSnapshot;
    snap.account = account;
    localStorage.setItem(cacheKey, JSON.stringify(snap));
  } catch {
    // ignore
  }
}
