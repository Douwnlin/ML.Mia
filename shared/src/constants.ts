/**
 * API paths and stable enums — update if FastAPI routes change; prefer deriving paths from OpenAPI in the long term.
 */
export const API_PREFIX = "" as const;

export const paths = {
  health: "/health",
  status: "/status",
  portfolio: "/portfolio",
  decision: "/decision",
  externalDecision: "/api/external/decision",
  externalHealth: "/api/external/health",
  simState: "/sim/state",
  simTrades: "/sim/trades",
  simConfig: "/sim/config",
  marketsScan: "/markets/scan",
  marketsRotation: "/markets/rotation",
} as const;

export const signalEnum = ["BUY", "SELL", "WAIT"] as const;
export type Signal = (typeof signalEnum)[number];
