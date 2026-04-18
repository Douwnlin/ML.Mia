"""
Stateless decision from external market snapshot (no DB, no OHLCV fetch).

Maps HTTP payload → Brain + indicator heuristics → BUY | SELL | HOLD + confidence + reasoning.
"""

from __future__ import annotations

import logging
import math
from typing import Any

from core.brain import Brain
from core.explainer import explain_trade

logger = logging.getLogger(__name__)

_FALLBACK = {
    "signal": "HOLD",
    "confidence": 0.0,
    "reasoning": ["Fallback: error in decision engine"],
}


def _num(x: Any, default: float | None = None) -> float | None:
    if x is None:
        return default
    try:
        v = float(x)
        if not math.isfinite(v):
            return default
        return v
    except (TypeError, ValueError):
        return default


def _clamp01(x: float) -> float:
    return max(0.0, min(1.0, x))


def compute_external_decision(payload: dict[str, Any]) -> dict[str, Any]:
    """
    Pure function: external snapshot → { signal, confidence, reasoning }.

    Never raises; on bad input returns HOLD with explanation (not _FALLBACK unless internal error).
    """
    reasoning: list[str] = []
    try:
        if not isinstance(payload, dict):
            return {
                "signal": "HOLD",
                "confidence": 0.0,
                "reasoning": ["Invalid payload: expected JSON object."],
            }

        symbol = str(payload.get("symbol") or "").strip() or "UNKNOWN"
        price = _num(payload.get("price"))
        if price is None or price <= 0:
            return {
                "signal": "HOLD",
                "confidence": 0.0,
                "reasoning": ["Missing or invalid price; provide positive numeric price."],
            }

        raw_ind = payload.get("indicators")
        ind: dict[str, Any] = raw_ind if isinstance(raw_ind, dict) else {}

        rsi = _num(ind.get("rsi"), 50.0)
        macd = _num(ind.get("macd"), 0.0)
        macd_sig = _num(ind.get("macdSignal"), 0.0)
        sma20 = _num(ind.get("sma20"), None)
        sma50 = _num(ind.get("sma50"), None)
        bu = _num(ind.get("bollingerUpper"), None)
        bl = _num(ind.get("bollingerLower"), None)

        if rsi is None:
            rsi = 50.0
        if macd is None:
            macd = 0.0
        if macd_sig is None:
            macd_sig = 0.0

        macd_hist = macd - macd_sig
        reasoning.append(f"Symbol {symbol} @ {price:.4f}")
        reasoning.append(f"MACD histogram {macd_hist:.5f} (line {macd:.5f} vs signal {macd_sig:.5f})")

        # Trend hint for Brain (up | down | hold)
        trend = "hold"
        if sma20 is not None and sma50 is not None:
            if sma20 > sma50 and price >= sma20:
                trend = "up"
                reasoning.append("SMA20 > SMA50 and price >= SMA20 -> uptrend bias.")
            elif sma20 < sma50 and price <= sma20:
                trend = "down"
                reasoning.append("SMA20 < SMA50 and price <= SMA20 -> downtrend bias.")
            else:
                reasoning.append("SMA stack ambiguous vs price -> neutral trend.")
        else:
            reasoning.append("SMA20/SMA50 missing -> RSI-based trend hint.")

        if trend == "hold":
            if rsi > 58:
                trend = "up"
                reasoning.append("RSI elevated -> mild bullish trend hint.")
            elif rsi < 42:
                trend = "down"
                reasoning.append("RSI depressed -> mild bearish trend hint.")
            else:
                reasoning.append("RSI near mid-range -> no directional trend from RSI.")

        brain_sig = Brain().decide({"trend": trend})
        reasoning.append(f"Brain.decide(trend={trend!r}) -> {brain_sig}")

        # Scenario for explainer
        if sma20 is not None and sma50 is not None and abs(sma20 - sma50) > 1e-9:
            scenario = "TREND"
        elif bu is not None and bl is not None:
            scenario = "RANGE"
        else:
            scenario = "UNKNOWN"

        ema_feat = "up" if trend == "up" else "down"
        if trend == "hold":
            ema_feat = "up" if rsi >= 50 else "down"

        # Score [-1, 1]
        score = 0.0
        if brain_sig == "buy":
            score += 0.45
        elif brain_sig == "sell":
            score -= 0.45

        # MACD alignment (scaled — typical hist small)
        score += max(-0.25, min(0.25, macd_hist * 0.08))

        # RSI momentum (centered)
        score += max(-0.2, min(0.2, (rsi - 50.0) / 100.0))

        if bu is not None and bl is not None and bu > bl:
            band_pos = (price - bl) / (bu - bl)
            reasoning.append(f"Bollinger position in band: {band_pos*100:.1f}% from lower to upper.")
            if band_pos > 0.92:
                score -= 0.12
                reasoning.append("Price near upper Bollinger -> fade-long / caution on buys.")
            elif band_pos < 0.08:
                score += 0.08
                reasoning.append("Price near lower Bollinger -> bounce risk / caution on shorts.")

        # Conflict: strong RSI overbought + buy brain
        if rsi > 72 and brain_sig == "buy":
            score -= 0.1
            reasoning.append("RSI overbought vs buy signal -> dampen conviction.")
        if rsi < 28 and brain_sig == "sell":
            score += 0.1
            reasoning.append("RSI oversold vs sell signal -> dampen conviction.")

        if score > 0.2:
            signal = "BUY"
        elif score < -0.2:
            signal = "SELL"
        else:
            signal = "HOLD"

        confidence = _clamp01(abs(score) * 1.15 + 0.12)
        if signal == "HOLD":
            confidence = _clamp01(max(0.15, confidence * 0.65))

        filters = {"correlation_block": False, "risk_block": False}
        explained = explain_trade(
            {"ema_trend": ema_feat},
            scenario,
            "EXTERNAL",
            confidence,
            filters,
        )
        for r in explained.get("reasons") or []:
            if r not in reasoning:
                reasoning.append(str(r))
        for b in explained.get("blocked_by") or []:
            reasoning.append(f"Blocked factor noted: {b}")

        out = {
            "signal": signal,
            "confidence": round(confidence, 4),
            "reasoning": reasoning[:24],
        }
        logger.info(
            "external_decision symbol=%s signal=%s confidence=%s",
            symbol,
            out["signal"],
            out["confidence"],
        )
        return out
    except Exception as exc:
        logger.exception("external_decision failed: %s", exc)
        return dict(_FALLBACK)


def safe_external_decision(payload: dict[str, Any]) -> dict[str, Any]:
    """Always returns valid keys; never raises."""
    try:
        out = compute_external_decision(payload)
        if not isinstance(out, dict):
            return dict(_FALLBACK)
        sig = str(out.get("signal", "HOLD")).upper()
        if sig == "WAIT":
            sig = "HOLD"
        if sig not in {"BUY", "SELL", "HOLD"}:
            sig = "HOLD"
        conf = _num(out.get("confidence"), 0.0)
        if conf is None:
            conf = 0.0
        conf = _clamp01(float(conf))
        reasons = out.get("reasoning")
        if not isinstance(reasons, list):
            reasons = [str(reasons)] if reasons is not None else []
        reasons = [str(x) for x in reasons][:32]
        return {"signal": sig, "confidence": conf, "reasoning": reasons}
    except Exception as exc:
        logger.exception("safe_external_decision: %s", exc)
        return dict(_FALLBACK)
