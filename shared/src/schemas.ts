import { z } from "zod";

import type {
  ActionResult,
  ExternalDecisionResponse,
  PortfolioResponse,
  SimStateResponse,
  SimTradeResponse,
} from "./types";

/**
 * Runtime parsers for fetch() — failures surface as ZodError (fail fast in dev / tests).
 * Field shapes must match `components.schemas.*` in `openapi.json` (repo `shared/`).
 */
export const brainDecisionMetadataSchema = z
  .object({
    pwin: z.number().min(0).max(1).default(0.5),
    regime: z.string().default(""),
    config_used: z.record(z.string(), z.unknown()).default({}),
    strategy_agent: z.string().default(""),
  })
  .passthrough();

export const externalDecisionResponseSchema: z.ZodType<ExternalDecisionResponse> = z.object({
  signal: z.enum(["BUY", "SELL", "WAIT"]),
  confidence: z.number(),
  entryQuality: z.number(),
  tradeGrade: z.enum(["A+", "A", "B", "C"]),
  positionSize: z.number(),
  tp: z.number(),
  sl: z.number(),
  reasoning: z.array(z.string()),
  metadata: brainDecisionMetadataSchema,
  version: z.string().min(1),
}) as z.ZodType<ExternalDecisionResponse>;

/**
 * POST /api/external/decision body (subset). Extra keys allowed; `config` is clamped server-side.
 * See `core/external_decision_config.py` for recognized `config` keys (camelCase or snake_case).
 */
export const externalDecisionRequestSchema = z
  .object({
    symbol: z.string().optional(),
    price: z.number().optional(),
    indicators: z.record(z.string(), z.unknown()).optional(),
    config: z.record(z.string(), z.unknown()).optional(),
    closes: z.array(z.number()).optional(),
    history: z.array(z.number()).optional(),
  })
  .passthrough();

export type ExternalDecisionRequest = z.infer<typeof externalDecisionRequestSchema>;

/** GET /sim/state */
export const simStateResponseSchema: z.ZodType<SimStateResponse> = z
  .object({
    running: z.boolean(),
    symbol: z.string(),
    symbols: z.array(z.string()),
    timeframe: z.string(),
    starting_capital: z.number(),
    equity: z.number(),
    peak_equity: z.number(),
    drawdown: z.number(),
    drawdown_mode: z.string(),
    max_pos_pct: z.number(),
    current_exposure: z.number(),
    brain_score: z.number(),
    brain_mode: z.string(),
    brain_max_exposure: z.number(),
    brain_max_positions: z.number(),
    market_sentiment: z.string(),
    news_risk_score: z.number(),
    news_positive_score: z.number(),
    execution_mode: z.string().optional(),
    runtime_config: z.record(z.string(), z.unknown()).optional(),
    updated_at: z.string().nullable().optional(),
  })
  .passthrough() as z.ZodType<SimStateResponse>;

/** PUT /sim/config | /sim/runtime-config */
export const actionResultSchema: z.ZodType<ActionResult> = z
  .object({
    ok: z.boolean().optional(),
    state: simStateResponseSchema,
  })
  .passthrough() as z.ZodType<ActionResult>;

/** Sim trade row — optional fields align with SimTradeResponse (all optionals explicit). */
export const simTradeResponseSchema: z.ZodType<SimTradeResponse> = z
  .object({
    timestamp: z.string(),
    symbol: z.string(),
    scenario: z.string().nullable().optional(),
    strategy: z.string().nullable().optional(),
    side: z.string(),
    entry: z.number(),
    exit: z.number(),
    gross_pnl: z.number(),
    fees: z.number(),
    pnl: z.number(),
    max_price_after_entry: z.number().nullable().optional(),
    min_price_after_entry: z.number().nullable().optional(),
    mfe_pct: z.number().nullable().optional(),
    mae_pct: z.number().nullable().optional(),
    duration_sec: z.number().nullable().optional(),
    trade_grade: z.string().nullable().optional(),
    market_regime: z.string().nullable().optional(),
    execution_mode: z.string().nullable().optional(),
  })
  .passthrough() as z.ZodType<SimTradeResponse>;

export const portfolioResponseSchema: z.ZodType<PortfolioResponse> = z
  .object({
    equity: z.array(z.number()),
    trades: z.array(z.record(z.unknown())),
    pnl: z.number(),
    realized_pnl: z.number().optional(),
    unrealized_pnl: z.number().optional(),
    open_positions: z.array(z.record(z.unknown())).optional(),
    closed_trade_count: z.number().optional(),
    open_position_count: z.number().optional(),
    cash: z.number().optional(),
    invested: z.number().optional(),
    gain_pot: z.number().optional(),
    audit_trades: z.array(z.record(z.unknown())).optional(),
    display_currency: z.string().optional(),
    display_currency_symbol: z.string().optional(),
    display_fx_per_usd: z.number().optional(),
    book_currency: z.string().optional(),
  })
  .passthrough() as z.ZodType<PortfolioResponse>;
