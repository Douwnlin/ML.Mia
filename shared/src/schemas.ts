import { z } from "zod";

import type { ExternalDecisionResponse, PortfolioResponse, SimTradeResponse } from "./types";

/**
 * Runtime parsers for fetch() — failures surface as ZodError (fail fast in dev / tests).
 * Field shapes must match `components.schemas.*` in shared/openapi.json.
 */
export const brainDecisionMetadataSchema = z.object({
  pwin: z.number(),
  regime: z.string(),
  config_used: z.record(z.string(), z.unknown()),
});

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
