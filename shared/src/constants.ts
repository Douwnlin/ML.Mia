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
  brainFeedback: "/api/brain/feedback",
  brainHealth: "/api/brain/health",
  learningPwinSummary: "/api/learning/pwin-summary",
  learningMemorySummary: "/api/learning/memory-summary",
  learningRotation: "/api/learning/rotation-snapshot",
  learningThresholdOptimizer: "/api/learning/threshold-optimizer",
  simState: "/sim/state",
  simTrades: "/sim/trades",
  simConfig: "/sim/config",
  simRuntimeConfig: "/sim/runtime-config",
  marketsScan: "/markets/scan",
  marketsRotation: "/markets/rotation",
} as const;

export const signalEnum = ["BUY", "SELL", "WAIT"] as const;
export type Signal = (typeof signalEnum)[number];
