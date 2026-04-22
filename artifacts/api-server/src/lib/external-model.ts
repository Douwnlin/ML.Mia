import { getLatestIndicators } from "./trading-engine.js";
import { logger } from "./logger.js";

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

export type ModelMeta = Pick<ExternalModelResult, "entryQuality" | "tradeGrade" | "positionSize">;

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
): Promise<ExternalModelResult | null> {
  try {
    const response = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ symbol, price, indicators }),
      signal: AbortSignal.timeout(10000),
    });
    if (!response.ok) {
      logger.warn({ symbol, status: response.status }, "external-model: non-2xx response, falling back");
      return null;
    }
    const data = await response.json() as {
      signal?: string;
      confidence?: number;
      reasoning?: string | string[];
      entryQuality?: number;
      tradeGrade?: string;
      positionSize?: number;
      takeProfitPct?: number;
      stopLossPct?: number;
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
    // tp/sl: must be finite, positive, and within sane bounds (0-50%).
    const takeProfitPct = typeof data.takeProfitPct === "number" && Number.isFinite(data.takeProfitPct)
      ? Math.min(Math.max(data.takeProfitPct, 0), 50)
      : null;
    const stopLossPct = typeof data.stopLossPct === "number" && Number.isFinite(data.stopLossPct)
      ? Math.min(Math.max(data.stopLossPct, 0), 50)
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
    if (isBrokenDefault) return null;
    return { signal, confidence, reasoning, entryQuality, tradeGrade, positionSize, takeProfitPct, stopLossPct, version };
  } catch (err) {
    logger.warn({ symbol, err: err instanceof Error ? err.message : String(err) }, "external-model: fetch failed, falling back");
    return null;
  }
}
