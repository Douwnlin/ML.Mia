import { pgTable, serial, text, real, integer, timestamp, boolean, jsonb, uniqueIndex } from "drizzle-orm/pg-core";
import { createInsertSchema } from "drizzle-zod";
import { z } from "zod/v4";

export const agentConfigTable = pgTable("agent_config", {
  id: serial("id").primaryKey(),
  strategy: text("strategy").notNull().default("momentum"),
  riskTolerance: text("risk_tolerance").notNull().default("medium"),
  maxPositionSize: real("max_position_size").notNull().default(10000),
  stopLossPercent: real("stop_loss_percent").notNull().default(5),
  takeProfitPercent: real("take_profit_percent").notNull().default(15),
  rebalanceInterval: text("rebalance_interval").notNull().default("1h"),
  executionTiming: text("execution_timing").notNull().default("auto"),
  enabled: boolean("enabled").notNull().default(true),
  externalModelUrl: text("external_model_url"),
  coinbaseApiKey: text("coinbase_api_key"),
  coinbaseApiSecret: text("coinbase_api_secret"),
  selectedSymbols: jsonb("selected_symbols").$type<string[]>().notNull().default([]),
  selectedSymbolsLive: jsonb("selected_symbols_live").$type<string[]>().notNull().default([]),
  selectedSymbolsPaper: jsonb("selected_symbols_paper").$type<string[]>().notNull().default([]),
  maxConcurrentTrades: integer("max_concurrent_trades").notNull().default(5),
  tradeSizeUsd: real("trade_size_usd"),
  tradeSizePercent: real("trade_size_percent"),
  paperCashAdjustment: real("paper_cash_adjustment").notNull().default(0),
  adaptiveTpSl: boolean("adaptive_tp_sl").notNull().default(false),
  // Dynamic asset rotation
  assetRotationEnabled: boolean("asset_rotation_enabled").notNull().default(false),
  assetRotationMaxActive: integer("asset_rotation_max_active").notNull().default(4),
  assetRotationCoreSlots: integer("asset_rotation_core_slots").notNull().default(3),
  assetRotationIntervalSec: integer("asset_rotation_interval_sec").notNull().default(900),
  assetRotationDisableCooldownSec: integer("asset_rotation_disable_cooldown_sec").notNull().default(1800),
  assetRotationLossStreak: integer("asset_rotation_loss_streak").notNull().default(3),
  assetRotationDrawdownPct: real("asset_rotation_drawdown_pct").notNull().default(8),
  assetRotationStickyBonus: real("asset_rotation_sticky_bonus").notNull().default(0.1),
  assetRotationLookbackTrades: integer("asset_rotation_lookback_trades").notNull().default(50),
  assetRotationAutoSwap: boolean("asset_rotation_auto_swap").notNull().default(true),
  // Master learning controls
  learningEnabled: boolean("learning_enabled").notNull().default(true),
  learningAggressiveness: real("learning_aggressiveness").notNull().default(0.5),
  // Auto-tuned confidence threshold (per mode). 0 = no gate.
  minConfidenceToBuyLive: real("min_confidence_to_buy_live").notNull().default(0),
  minConfidenceToBuyPaper: real("min_confidence_to_buy_paper").notNull().default(0),
  // Master AI auto-config controls. When enabled, the auto-config tuner
  // periodically proposes adjustments to a small whitelist of behaviour
  // parameters and applies them only when expected performance improves and
  // stability is preserved. Aggressiveness scales the size of each step and
  // the speed of the trigger cadence (0 = conservative, 1 = aggressive).
  // userOverrides records field names the user has explicitly set via the UI
  // — auto-config will refuse to touch those fields until the user clears
  // the override (preserving full user control as a hard guarantee).
  autoConfigEnabled: boolean("auto_config_enabled").notNull().default(false),
  autoConfigAggressiveness: real("auto_config_aggressiveness").notNull().default(0.3),
  autoConfigUserOverrides: jsonb("auto_config_user_overrides").$type<string[]>().notNull().default([]),
  autoConfigLastRunAt: timestamp("auto_config_last_run_at"),
  updatedAt: timestamp("updated_at").defaultNow().notNull(),
});

export const parameterOverridesTable = pgTable("parameter_overrides", {
  id: serial("id").primaryKey(),
  scope: text("scope").notNull(),
  paramKey: text("param_key").notNull(),
  pinnedValue: jsonb("pinned_value").$type<unknown>(),  // when null, optimizer skips updating
  pinnedUntil: timestamp("pinned_until"),                // when null, no expiry
  reason: text("reason").notNull().default(""),
  createdAt: timestamp("created_at").defaultNow().notNull(),
}, (t) => ({
  uniqParam: uniqueIndex("parameter_overrides_param_uniq").on(t.scope, t.paramKey),
}));

export const tradesTable = pgTable("trades", {
  id: serial("id").primaryKey(),
  symbol: text("symbol").notNull(),
  action: text("action").notNull(),
  quantity: real("quantity").notNull(),
  price: real("price").notNull(),
  confidence: real("confidence").notNull(),
  pnl: real("pnl"),
  strategy: text("strategy").notNull(),
  reasoning: text("reasoning").notNull(),
  mode: text("mode").notNull().default("live"),
  timestamp: timestamp("timestamp").defaultNow().notNull(),
});

export const positionsTable = pgTable("positions", {
  id: serial("id").primaryKey(),
  symbol: text("symbol").notNull(),
  quantity: real("quantity").notNull(),
  avgCost: real("avg_cost").notNull(),
  mode: text("mode").notNull().default("live"),
  openedAt: timestamp("opened_at").defaultNow().notNull(),
  tpPercentOverride: real("tp_percent_override"),
  slPercentOverride: real("sl_percent_override"),
  tradeGrade: text("trade_grade"),
  // Max favorable / min adverse price seen since open (for MFE/MAE learning).
  mfePrice: real("mfe_price"),
  maePrice: real("mae_price"),
  regimeAtEntry: text("regime_at_entry"),
  // Snapshot of indicators captured at BUY time so the p(win) trainer can
  // learn from true entry-time features (no leakage from close-time data).
  entrySnapshot: jsonb("entry_snapshot").$type<Record<string, number | null>>(),
  entryStrategy: text("entry_strategy"),
});

// One row per CLOSED trade. Captures the full outcome with MFE/MAE so the
// exit-optimizer can learn ideal TP/SL per (grade, regime).
export const tradeOutcomesTable = pgTable("trade_outcomes", {
  id: serial("id").primaryKey(),
  symbol: text("symbol").notNull(),
  mode: text("mode").notNull(),
  entryPrice: real("entry_price").notNull(),
  exitPrice: real("exit_price").notNull(),
  quantity: real("quantity").notNull(),
  pnl: real("pnl").notNull(),
  pnlPercent: real("pnl_percent").notNull(),
  mfePercent: real("mfe_percent").notNull().default(0),
  maePercent: real("mae_percent").notNull().default(0),
  holdSeconds: integer("hold_seconds").notNull().default(0),
  regime: text("regime").notNull().default("unknown"),
  tradeGrade: text("trade_grade"),
  exitReason: text("exit_reason").notNull().default("agent"),
  closedAt: timestamp("closed_at").defaultNow().notNull(),
});

export const securedEarningsTable = pgTable("secured_earnings", {
  id: serial("id").primaryKey(),
  mode: text("mode").notNull(),
  amount: real("amount").notNull(),
  symbol: text("symbol").notNull(),
  source: text("source").notNull(),
  tradeId: integer("trade_id"),
  createdAt: timestamp("created_at").defaultNow().notNull(),
});

export const portfolioSnapshotsTable = pgTable("portfolio_snapshots", {
  id: serial("id").primaryKey(),
  date: text("date").notNull(),
  portfolioValue: real("portfolio_value").notNull(),
  cashBalance: real("cash_balance").notNull(),
  benchmarkValue: real("benchmark_value").notNull(),
  dailyReturn: real("daily_return").notNull().default(0),
  createdAt: timestamp("created_at").defaultNow().notNull(),
});

export const strategyMemoryTable = pgTable("strategy_memory", {
  id: serial("id").primaryKey(),
  strategy: text("strategy").notNull(),
  symbol: text("symbol").notNull(),
  regime: text("regime").notNull().default("unknown"),
  mode: text("mode").notNull().default("paper"),
  wins: integer("wins").notNull().default(0),
  losses: integer("losses").notNull().default(0),
  totalPnl: real("total_pnl").notNull().default(0),
  totalPnlPct: real("total_pnl_pct").notNull().default(0),
  sampleCount: integer("sample_count").notNull().default(0),
  bestPnlPct: real("best_pnl_pct").notNull().default(0),
  worstPnlPct: real("worst_pnl_pct").notNull().default(0),
  lastUpdated: timestamp("last_updated").defaultNow().notNull(),
}, (t) => ({
  uniqContext: uniqueIndex("strategy_memory_context_uniq").on(t.strategy, t.symbol, t.regime, t.mode),
}));

export const tradeLessonsTable = pgTable("trade_lessons", {
  id: serial("id").primaryKey(),
  symbol: text("symbol").notNull(),
  strategy: text("strategy").notNull(),
  regime: text("regime").notNull().default("unknown"),
  mode: text("mode").notNull().default("paper"),
  outcome: text("outcome").notNull(),
  entryPrice: real("entry_price").notNull(),
  exitPrice: real("exit_price").notNull(),
  pnl: real("pnl").notNull(),
  pnlPct: real("pnl_pct").notNull(),
  holdSeconds: integer("hold_seconds").notNull().default(0),
  signalSnapshot: jsonb("signal_snapshot").$type<Record<string, unknown>>().notNull().default({}),
  lesson: text("lesson").notNull(),
  createdAt: timestamp("created_at").defaultNow().notNull(),
});

export const parameterChangesTable = pgTable("parameter_changes", {
  id: serial("id").primaryKey(),
  scope: text("scope").notNull(), // e.g. "exit-optimizer", "asset-rotation", "entry-threshold"
  paramKey: text("param_key").notNull(), // e.g. "tpSl:A:bullish_trend", "disabled:TSLA"
  oldValue: jsonb("old_value").$type<unknown>(),
  newValue: jsonb("new_value").$type<unknown>().notNull(),
  reason: text("reason").notNull(),
  source: text("source").notNull().default("auto"), // "auto" | "manual" | "system"
  status: text("status").notNull().default("applied"), // "applied" | "reverted"
  metadata: jsonb("metadata").$type<Record<string, unknown>>().notNull().default({}),
  createdAt: timestamp("created_at").defaultNow().notNull(),
  revertedAt: timestamp("reverted_at"),
});

export const pwinModelsTable = pgTable("pwin_models", {
  id: serial("id").primaryKey(),
  mode: text("mode").notNull(),
  weights: jsonb("weights").$type<Record<string, number>>().notNull().default({}),
  bias: real("bias").notNull().default(0),
  featureNames: jsonb("feature_names").$type<string[]>().notNull().default([]),
  sampleCount: integer("sample_count").notNull().default(0),
  accuracy: real("accuracy").notNull().default(0),
  brierScore: real("brier_score").notNull().default(0),
  trainedAt: timestamp("trained_at").defaultNow().notNull(),
}, (t) => ({
  modeIdx: uniqueIndex("pwin_models_mode_uniq").on(t.mode),
}));

export type PwinModel = typeof pwinModelsTable.$inferSelect;

export const insertTradeSchema = createInsertSchema(tradesTable).omit({ id: true, timestamp: true });
export type InsertTrade = z.infer<typeof insertTradeSchema>;
export type Trade = typeof tradesTable.$inferSelect;
export type Position = typeof positionsTable.$inferSelect;
export type AgentConfig = typeof agentConfigTable.$inferSelect;
export type PortfolioSnapshot = typeof portfolioSnapshotsTable.$inferSelect;
export type SecuredEarning = typeof securedEarningsTable.$inferSelect;
export type StrategyMemory = typeof strategyMemoryTable.$inferSelect;
export type TradeLesson = typeof tradeLessonsTable.$inferSelect;
