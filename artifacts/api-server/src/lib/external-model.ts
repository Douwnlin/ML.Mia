import { getLatestIndicators } from "./trading-engine.js";
import { logger } from "./logger.js";
import type { BrainConfig } from "./agent-config.js";

export type TradeGrade = "A+" | "A" | "B" | "C";

export interface ExternalModelResult {
  signal: "BUY" | "SELL" | "HOLD";
  confidence: number;
  reasoning: string[];
  /** 0-1 score from upgraded MIA combining bounce + trend + volatility. */
  entryQuality: number | null;
  /** Letter grade for the trade. C = rejected (do not execute). */
  tradeGrade: TradeGrade | null;
  /** 0-1 fraction of the per-symbol budget MIA recommends deploying. */
  positionSize: number | null;
  /** Brain-recommended take-profit % (e.g. 2.5 = +2.5%). null = use local adaptive. */
  takeProfitPct: number | null;
  /** Brain-recommended stop-loss % (positive number, e.g. 1.0 = -1.0%). null = use local adaptive. */
  stopLossPct: number | null;
  /** Brain version string for compat tracking. null if brain didn't send one. */
  version: string | null;
}

/**
 * Expected brain version. Set via env var EXTERNAL_MODEL_VERSION (e.g. "v2").
 * When set, mismatches are logged as warnings on every decision. Leave unset
 * to disable the check.
 */
const EXPECTED_MODEL_VERSION = process.env.EXTERNAL_MODEL_VERSION ?? null;

/**
 * What to do when the brain is unreachable, returns malformed data, or returns
 * a degenerate "broken default" payload:
 *   - "hold"  (default): synthesize a HOLD decision so the agent does NOTHING.
 *                        This is the spec-mandated fail-safe — no trades execute
 *                        until the brain is healthy again.
 *   - "local"           : fall back to the agent's built-in technical strategy
 *                        (RSI/MACD/Bollinger). Trades continue but without
 *                        brain guidance. Use this only if you trust the local
 *                        strategy more than no-trade in an outage.
 * Override via env var EXTERNAL_MODEL_FAIL_MODE.
 */
const FAIL_MODE: "hold" | "local" =
  process.env.EXTERNAL_MODEL_FAIL_MODE === "local" ? "local" : "hold";

function failureResult(reason: string): ExternalModelResult | null {
  if (FAIL_MODE === "local") return null; // legacy: caller uses local strategy
  return {
    signal: "HOLD",
    confidence: 0,
    reasoning: [`[brain unavailable: ${reason}] — defaulting to HOLD per fail-safe policy`],
    entryQuality: null,
    tradeGrade: null,
    positionSize: null,
    takeProfitPct: null,
    stopLossPct: null,
    version: null,
  };
}

export type ModelMeta = Pick<
  ExternalModelResult,
  "entryQuality" | "tradeGrade" | "positionSize" | "takeProfitPct" | "stopLossPct"
>;

export function clamp01(n: number): number {
  return Math.min(Math.max(n, 0), 1);
}

export function normalizeSignal(raw: string | undefined): "BUY" | "SELL" | "HOLD" {
  // MIA may emit "WAIT" — treat as HOLD for our action vocabulary.
  const s = (raw ?? "").toUpperCase();
  if (s === "BUY" || s === "SELL") return s;
  return "HOLD";
}

export function normalizeGrade(raw: unknown): TradeGrade | null {
  if (typeof raw !== "string") return null;
  const v = raw.toUpperCase().trim();
  if (v === "A+" || v === "A" || v === "B" || v === "C") return v as TradeGrade;
  return null;
}

/**
 * Tag reasoning with MIA's grade/quality/size, and reject grade-C trades by
 * forcing HOLD. Returns the (possibly rewritten) signal + reasoning, plus the
 * size multiplier (0-1) to apply to BUY quantity. When `meta` is null
 * (built-in fallback in use), nothing changes and multiplier is 1.
 */
export function applyMiaGrade(
  signal: "BUY" | "SELL" | "HOLD",
  reasoning: string[],
  meta: ModelMeta | null,
  /**
   * Agent confidence (0-1) and the user's min-confidence-to-buy floor for the
   * current mode. When both are provided and a Grade C trade still satisfies
   * EQ ≥ 0.2 AND confidence ≥ minConfidenceToBuy, the trade is allowed at
   * 50% size instead of being forced to HOLD. This prevents permanent
   * trade-starvation when the brain grades conservatively.
   */
  confidence?: number,
  minConfidenceToBuy?: number,
): { signal: "BUY" | "SELL" | "HOLD"; reasoning: string[]; sizeMult: number } {
  if (!meta) return { signal, reasoning, sizeMult: 1 };
  const tags: string[] = [];
  if (meta.tradeGrade) tags.push(`grade ${meta.tradeGrade}`);
  if (meta.entryQuality !== null) tags.push(`EQ ${(meta.entryQuality * 100).toFixed(0)}%`);
  if (meta.positionSize !== null) tags.push(`size ${(meta.positionSize * 100).toFixed(0)}%`);
  const tagged = tags.length > 0 ? [`[MIA: ${tags.join(", ")}]`, ...reasoning] : reasoning;
  // Detect MIA returning degenerate "default" output: grade C with EQ=0 AND size=0.
  // This means MIA hasn't actually scored the setup (likely an upstream bug). When
  // that happens, ignore the grade gate and let the signal/conf flow through with
  // a neutral half-size, instead of blocking every trade indefinitely.
  const isDegenerate =
    meta.tradeGrade === "C" &&
    (meta.entryQuality === 0 || meta.entryQuality === null) &&
    (meta.positionSize === 0 || meta.positionSize === null);
  if (isDegenerate) {
    return {
      signal,
      reasoning: ["[MIA returned degenerate output (grade C / EQ 0 / size 0) — ignoring grade gate, using signal directly]", ...tagged],
      sizeMult: 0.5,
    };
  }
  if (meta.tradeGrade === "C") {
    // Confidence-floor override: if the brain grades C but the trade is still
    // within the user's risk envelope (entry quality is non-trivial AND agent
    // confidence clears the configured min-confidence-to-buy gate), allow the
    // trade at half size rather than starving the strategy of entries.
    const eqOk = meta.entryQuality !== null && meta.entryQuality >= 0.2;
    const confOk =
      typeof confidence === "number" &&
      typeof minConfidenceToBuy === "number" &&
      confidence >= minConfidenceToBuy;
    if (eqOk && confOk) {
      return {
        signal,
        reasoning: ["[Grade C overridden by confidence threshold]", ...tagged],
        sizeMult: 0.5,
      };
    }
    return {
      signal: "HOLD",
      reasoning: ["[Grade C — trade rejected by MIA]", ...tagged],
      sizeMult: 0,
    };
  }
  const sizeMult = meta.positionSize !== null ? meta.positionSize : 1;
  return { signal, reasoning: tagged, sizeMult };
}

export async function callExternalModel(
  url: string,
  symbol: string,
  price: number,
  indicators: ReturnType<typeof getLatestIndicators>,
  /**
   * Validated/clamped UI configuration to forward to the brain. Use
   * buildBrainConfig(row, mode) at the call site. Pass null only for the
   * health probe — the brain will fall back to its own internal defaults.
   */
  config: BrainConfig | null = null,
): Promise<ExternalModelResult | null> {
  try {
    const response = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ symbol, price, indicators, config }),
      signal: AbortSignal.timeout(10000),
    });
    if (!response.ok) {
      logger.warn({ symbol, status: response.status }, "external-model: non-2xx response");
      return failureResult(`HTTP ${response.status}`);
    }
    // Brain v2 contract (per shared/openapi.json on the brain repo):
    //   tp / sl are FRACTIONS of price (0.02 = 2%, range tp 0..0.5, sl 0.001..0.35).
    //   We convert to percent here to match the agent's internal "Percent" units.
    const data = await response.json() as {
      signal?: string;
      confidence?: number;
      reasoning?: string | string[];
      entryQuality?: number;
      tradeGrade?: string;
      positionSize?: number;
      tp?: number;
      sl?: number;
      version?: string;
    };
    // Spec §7: log raw API response for traceability.
    logger.debug({ symbol, raw: data }, "external-model: raw decision");
    // Spec §9: version check — warn on mismatch (non-blocking).
    const version = typeof data.version === "string" ? data.version : null;
    if (EXPECTED_MODEL_VERSION && version !== EXPECTED_MODEL_VERSION) {
      logger.warn(
        { symbol, expected: EXPECTED_MODEL_VERSION, received: version },
        "external-model: version mismatch — proceeding but verify brain compatibility",
      );
    }
    const signal = normalizeSignal(data.signal);
    const confidence = typeof data.confidence === "number" ? clamp01(data.confidence) : 0.5;
    const reasoning = Array.isArray(data.reasoning)
      ? data.reasoning
      : typeof data.reasoning === "string"
      ? [data.reasoning]
      : [`External model returned signal: ${signal}`];
    const entryQuality = typeof data.entryQuality === "number" ? clamp01(data.entryQuality) : null;
    const tradeGrade = normalizeGrade(data.tradeGrade);
    const positionSize = typeof data.positionSize === "number" ? clamp01(data.positionSize) : null;
    // tp/sl arrive as fractions (0.02 = 2%); convert to percent and clamp to
    // brain-spec ranges: tp 0.1..50%, sl 0.1..35%. Values ≤ 0 (or non-numeric)
    // are treated as "brain did not specify" → null, so caller falls through
    // to adaptive-learned values, then to agent-config defaults. A 0% TP would
    // cause positions to instantly close at breakeven on the first risk-monitor
    // tick, so we never trust it as a real target.
    const takeProfitPct = typeof data.tp === "number" && Number.isFinite(data.tp) && data.tp > 0
      ? Math.min(Math.max(data.tp * 100, 0.1), 50)
      : null;
    const stopLossPct = typeof data.sl === "number" && Number.isFinite(data.sl) && data.sl > 0
      ? Math.min(Math.max(data.sl * 100, 0.1), 35)
      : null;
    // Detect MIA's "broken default" response: HOLD with degenerate metadata
    // (grade C, EQ 0, size 0). The upstream model is currently returning this
    // constant payload — its scoring pipeline isn't producing a real opinion.
    // Treat it as "model unavailable" so the caller falls back to the local
    // technical signal (RSI/MACD/Bollinger/etc.) instead of always HOLDing.
    // We DO trust degenerate BUY/SELL signals (handled in applyMiaGrade) since
    // those carry directional information; only degenerate HOLD is meaningless.
    const isBrokenDefault =
      signal === "HOLD" &&
      tradeGrade === "C" &&
      (entryQuality === 0 || entryQuality === null) &&
      (positionSize === 0 || positionSize === null);
    if (isBrokenDefault) return failureResult("brain returned degenerate default payload");
    return { signal, confidence, reasoning, entryQuality, tradeGrade, positionSize, takeProfitPct, stopLossPct, version };
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err);
    logger.warn({ symbol, err: msg }, "external-model: fetch failed");
    return failureResult(msg);
  }
}
