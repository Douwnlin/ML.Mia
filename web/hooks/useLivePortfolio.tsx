"use client";

import { createContext, useContext, type ReactNode } from "react";

/** Snapshot aligned with backend `portfolio` WebSocket field + GET /sim/portfolio. */
export type LivePortfolioSnapshot = {
  cash: number;
  invested: number;
  gainPot: number;
  pnl: number;
};

const LivePortfolioContext = createContext<LivePortfolioSnapshot | null | undefined>(undefined);

export function LivePortfolioProvider({
  value,
  children,
}: {
  value: LivePortfolioSnapshot | null;
  children: ReactNode;
}) {
  return <LivePortfolioContext.Provider value={value}>{children}</LivePortfolioContext.Provider>;
}

/** Paper / sim ledger breakdown; null when provider missing or no data yet. */
export function useLivePortfolio(): LivePortfolioSnapshot | null {
  const v = useContext(LivePortfolioContext);
  if (v === undefined) {
    return null;
  }
  return v;
}
