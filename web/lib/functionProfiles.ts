/**
 * Mirror of `core/function_profiles.py` — display hints only; API is source of truth.
 */
export type ExpectedFrequency = "continuous" | "per_trade" | "on_demand" | "conditional" | "event";

export type FunctionProfile = {
  expected_frequency: ExpectedFrequency;
  idle_allowed: boolean;
};

/** Subset for docs / UI; full map lives on each runtime-health row from the API. */
export const FUNCTION_PROFILES_PARTIAL: Record<string, FunctionProfile> = {
  "Brain.decide": { expected_frequency: "continuous", idle_allowed: false },
  "OrderManager.submit_order": { expected_frequency: "per_trade", idle_allowed: true },
  "ExecutionModel.execute_entry": { expected_frequency: "per_trade", idle_allowed: true },
  "broadcast_decisions_per_client": { expected_frequency: "event", idle_allowed: true },
};

export type DisplayStatus = "ONLINE" | "IDLE" | "OFFLINE" | "ERROR";
