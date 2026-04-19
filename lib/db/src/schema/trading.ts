import { pgTable, serial, text, real, integer, timestamp, boolean, jsonb } from "drizzle-orm/pg-core";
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
  maxConcurrentTrades: integer("max_concurrent_trades").notNull().default(5),
  tradeSizeUsd: real("trade_size_usd"),
  tradeSizePercent: real("trade_size_percent"),
  paperCashAdjustment: real("paper_cash_adjustment").notNull().default(0),
  updatedAt: timestamp("updated_at").defaultNow().notNull(),
});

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

export const insertTradeSchema = createInsertSchema(tradesTable).omit({ id: true, timestamp: true });
export type InsertTrade = z.infer<typeof insertTradeSchema>;
export type Trade = typeof tradesTable.$inferSelect;
export type Position = typeof positionsTable.$inferSelect;
export type AgentConfig = typeof agentConfigTable.$inferSelect;
export type PortfolioSnapshot = typeof portfolioSnapshotsTable.$inferSelect;
export type SecuredEarning = typeof securedEarningsTable.$inferSelect;
