import { z } from "zod";

/**
 * Mirrors `SimConfigUpdate` in OpenAPI — validate UI payloads before PUT /sim/config.
 * If this diverges from `openapi.json` / `config.schema.json` in repo `shared/`, typecheck + runtime parse will fail.
 */
export const simConfigUpdateSchema = z.object({
  symbols: z.array(z.string()).min(1).max(5),
  timeframe: z.string().min(1),
  starting_capital: z.number().positive(),
  max_pos_pct: z.number().positive().max(1),
  runtime_config: z.union([z.record(z.string(), z.unknown()), z.null()]).optional(),
});

export type SimConfigUpdateInput = z.infer<typeof simConfigUpdateSchema>;

/** PUT /sim/runtime-config — shallow merge patch into persisted runtime_config. */
export const runtimeConfigUpdateSchema = z.object({
  patch: z.record(z.string(), z.unknown()).default({}),
});

export type RuntimeConfigUpdateInput = z.infer<typeof runtimeConfigUpdateSchema>;

export const simResetRequestSchema = z.object({
  symbols: z.array(z.string()).min(1).max(5).default(["BTC-USD"]),
  timeframe: z.string().default("15m"),
  starting_capital: z.number().positive().default(10000),
  max_pos_pct: z.number().positive().max(1).default(0.02),
});
