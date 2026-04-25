"""
Stateless decision from external market snapshot (no DB, no OHLCV fetch).

Agent-aligned pipeline (paper/live identical — same code path; executionMode selects thresholds):
  market_data → indicators → regime (features) → p(win) → base confidence
  → dynamic config filtering (auto-config, min confidence paper/live) → entry quality + sizing
  → TP/SL (confident BUY|SELL: config + adaptive; else tp=0 + baseline sl) → validate → JSON.

Optional `config` in payload: clamped soft constraints (sizing, TP/SL overlays, thresholds, filters).

Wire API maps internal HOLD → WAIT; never returns HOLD.
"""

from __future__ import annotations

import logging
import math
from typing import Any

from core.brain import Brain
from core.explainer import explain_trade
from quant.feature_engine import returns_from_closes, rolling_volatility, z_score as q_z
from quant.feature_vector import build_ml_feature_vector
from quant.signal_engine import (
    combine_quant_signals,
    mean_reversion_signal,
    momentum_signal,
    volatility_regime_signal,
)
from core.confidence_calibrator import calibrate as mia_calibrate_confidence
from core.regime_engine import classify_regime_from_features
from core.risk_scoring import risk_weighted_decision
from core.decision_api_fields import default_api_quality_fields, merge_api_quality_fields
from core.external_decision_config import (
    apply_external_config_overlay,
    apply_external_position_cap,
    apply_learning_aware_quality_adjustments,
    clamp_external_request_config,
    config_used_for_api,
    effective_min_confidence_to_buy,
    prepare_external_request_payload,
)
from core.external_decision_contract import (
    MIA_EXTERNAL_DECISION_API_VERSION,
    default_decision_metadata,
    format_safe_fallback_reason,
    resolve_external_tp_sl_for_api,
    validate_external_decision,
)
from core.persistence import load_sim_state
from core.agent_learning import normalize_learning_mode, predict_pwin_probability
from core.learning_features import build_feature_vector_from_external_payload
from core.rl_policy import policy_score_for_signal
from core.strategy_agents import StrategyAgentContext, run_multi_agent_stack

logger = logging.getLogger(__name__)

_FALLBACK = {
    "signal": "HOLD",
    "confidence": 0.0,
    **default_api_quality_fields(),
    "reasoning": [format_safe_fallback_reason("error in decision engine")],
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


def _execution_mode_from_payload(payload: dict[str, Any]) -> str:
    for key in ("executionMode", "execution_mode"):
        if key in payload and payload[key] is not None:
            return normalize_learning_mode(payload[key])
    cfg = payload.get("config")
    if isinstance(cfg, dict):
        for key in ("executionMode", "execution_mode"):
            if key in cfg and cfg[key] is not None:
                return normalize_learning_mode(cfg[key])
    return "SIM"


def _predicted_regime_from_payload(payload: dict[str, Any]) -> str | None:
    def _norm_val(v: Any) -> str | None:
        if v is None:
            return None
        s = str(v).strip()
        if not s or s.lower() in ("null", "none", "unknown", "nan"):
            return None
        return s

    for key in ("predictedRegime", "predicted_regime"):
        if key in payload:
            return _norm_val(payload[key])
    cfg = payload.get("config")
    if isinstance(cfg, dict):
        for key in ("predictedRegime", "predicted_regime"):
            if key in cfg:
                return _norm_val(cfg[key])
    return None


def _p_win_override_from_payload(payload: dict[str, Any]) -> float | None:
    def _coerce(v: Any) -> float | None:
        if v is None:
            return None
        try:
            x = float(v)
            if not math.isfinite(x):
                return None
            return max(0.0, min(1.0, x))
        except (TypeError, ValueError):
            return None

    for key in ("pWin", "p_win", "probabilityWin", "probability_win"):
        if key in payload:
            return _coerce(payload[key])
    cfg = payload.get("config")
    if isinstance(cfg, dict):
        for key in ("pWin", "p_win", "probabilityWin", "probability_win"):
            if key in cfg:
                return _coerce(cfg[key])
    return None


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
                "reasoning": [format_safe_fallback_reason("expected JSON object in request body")],
            }

        payload, ext, schema_cfg_err = prepare_external_request_payload(payload)
        if schema_cfg_err:
            reasoning.append(
                "Config contract (shared/config.schema.json): removed invalid value(s) — "
                + " | ".join(schema_cfg_err[:4])[:500]
            )
        if isinstance(payload.get("config"), dict) and payload["config"]:
            reasoning.append("External config: soft constraints active (values clamped server-side).")

        exe_mode = _execution_mode_from_payload(payload)
        pred_regime_agent = _predicted_regime_from_payload(payload)
        regime_uncertain = pred_regime_agent is None

        if not ext.get("auto_config_enabled", True):
            return {
                "signal": "HOLD",
                "confidence": 0.0,
                "reasoning": [
                    format_safe_fallback_reason(
                        "auto-config disabled (autoConfigEnabled=false); no directional trades"
                    )
                ],
                "_p_win": 0.5,
                "_regime_uncertain": regime_uncertain,
            }

        symbol = str(payload.get("symbol") or "").strip() or "UNKNOWN"
        price = _num(payload.get("price"))
        if price is None or price <= 0:
            return {
                "signal": "HOLD",
                "confidence": 0.0,
                "reasoning": [
                    format_safe_fallback_reason(
                        "missing or invalid price; provide positive numeric price"
                    )
                ],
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

        hist: list[float] = []
        raw_hist = payload.get("closes") or payload.get("history")
        if isinstance(raw_hist, list):
            for x in raw_hist:
                v = _num(x)
                if v is not None and v > 0:
                    hist.append(float(v))
        fv = build_ml_feature_vector(hist) if len(hist) >= 15 else None
        has_returns_core = fv is not None
        if has_returns_core:
            reasoning.append(
                "Returns-first: log-return features (vol/Sharpe/z/momentum/MDD/skew/kurt/EWMA); "
                "RSI/MACD down-weighted vs quant path (PDF spec)."
            )

        scenario_pre = "UNKNOWN"
        if sma20 is not None and sma50 is not None and abs(sma20 - sma50) > 1e-9:
            scenario_pre = "TREND"
        elif bu is not None and bl is not None:
            scenario_pre = "RANGE"

        regime_pack_early = None
        if has_returns_core and fv is not None:
            try:
                regime_pack_early = classify_regime_from_features(
                    float(fv.get("volatility", 0.0) or 0.0),
                    float(fv.get("trend_strength", 0.0) or 0.0),
                    float(fv.get("z_score", 0.0) or 0.0),
                )
            except (TypeError, ValueError, ArithmeticError):
                regime_pack_early = None
        regime_label_for_ma = (
            str(regime_pack_early.get("regime", scenario_pre)) if regime_pack_early else str(scenario_pre)
        )

        vol_proxy_ma = 0.0
        if has_returns_core and fv is not None:
            vol_proxy_ma = float(
                max(0.0, min(1.0, abs(float(fv.get("volatility", 0.0) or 0.0)) * 6.0))
            )

        skip_classic_path = False
        signal = "HOLD"
        confidence = 0.0
        score = 0.0
        scenario = scenario_pre
        ma_tags: dict[str, Any] = {}

        if ext.get("multi_agent_enabled", True):
            ctx_ma = StrategyAgentContext(
                price=float(price),
                rsi=float(rsi),
                macd=float(macd),
                macd_sig=float(macd_sig),
                sma20=float(sma20) if sma20 is not None else None,
                sma50=float(sma50) if sma50 is not None else None,
                bu=float(bu) if bu is not None else None,
                bl=float(bl) if bl is not None else None,
                fv=fv if isinstance(fv, dict) else None,
                hist=list(hist),
                regime_label=regime_label_for_ma,
            )
            mar = run_multi_agent_stack(
                payload=payload,
                ext=ext,
                ctx=ctx_ma,
                exe_mode=exe_mode,
                pred_regime_agent=pred_regime_agent,
                regime_uncertain=regime_uncertain,
                p_win_override=_p_win_override_from_payload(payload),
                entry_q_est_base=0.45,
                vol_proxy=vol_proxy_ma,
            )
            sig_ma = str(mar.signal).upper()
            signal = sig_ma if sig_ma in ("BUY", "SELL", "HOLD") else "HOLD"
            confidence = float(mar.selection_score)
            score = float(mar.score_proxy)
            reasoning.extend(mar.reasoning)
            if regime_pack_early:
                reasoning.append(
                    f"MIA regime: {regime_pack_early['regime']} (conf={float(regime_pack_early['confidence']):.2f})."
                )
            skip_classic_path = True
            ma_tags["_selected_strategy_agent"] = str(mar.primary_agent_id or "")
            ma_tags["_secondary_strategy_agent"] = str(mar.secondary_agent_id or "")
            ma_tags["_multi_agent_position_factor"] = float(mar.position_size_factor)
            ma_tags["_multi_agent_grade"] = str(mar.agent_grade)

        macd_hist = macd - macd_sig
        reasoning.append(f"Symbol {symbol} @ {price:.4f}")
        reasoning.append(f"MACD histogram {macd_hist:.5f} (line {macd:.5f} vs signal {macd_sig:.5f})")

        if not skip_classic_path:
            # Trend: SMAs first; else momentum from log-returns; else RSI (indicators optional)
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
            elif has_returns_core and fv is not None:
                ts = float(fv.get("trend_strength", 0.0) or 0.0)
                if ts > 0.12:
                    trend = "up"
                    reasoning.append(f"No SMA: log-return momentum -> up (trend_strength={ts:.3f}).")
                elif ts < -0.12:
                    trend = "down"
                    reasoning.append(f"No SMA: log-return momentum -> down (trend_strength={ts:.3f}).")
                else:
                    reasoning.append("No SMA: return momentum neutral -> RSI trend hint.")
            else:
                reasoning.append("SMA20/SMA50 missing (no 15+ closes) -> RSI-based trend hint.")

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

            # Indicators optional vs returns-first path (Bloch / strategies papers)
            ind_weight = 0.34 if has_returns_core else 1.0

            # MACD alignment (scaled — typical hist small)
            score += max(-0.25, min(0.25, macd_hist * 0.08)) * ind_weight

            # RSI momentum (centered)
            score += max(-0.2, min(0.2, (rsi - 50.0) / 100.0)) * ind_weight

            # Quant layer: MR z=±2 (strategies paper); return z + momentum + vol regime when history exists
            q_signals: list[dict] = []
            if bu is not None and bl is not None and bu > bl:
                mid_bb = 0.5 * (bu + bl)
                sigma_bb = max((bu - bl) / 4.0, 1e-9)
                z_bb = q_z(float(price), mid_bb, sigma_bb)
                q_signals.append(mean_reversion_signal(z_bb, entry=ext["mean_reversion_z"]))

            if has_returns_core and fv is not None:
                try:
                    q_signals.append(
                        mean_reversion_signal(
                            float(fv.get("z_score", 0.0) or 0.0),
                            entry=ext["mean_reversion_z"],
                        )
                    )
                    q_signals.append(
                        momentum_signal(
                            float(fv.get("return_1m", 0.0) or 0.0),
                            float(fv.get("return_5m", 0.0) or 0.0) / 5.0,
                            threshold=ext["momentum_threshold"],
                        )
                    )
                    rets = returns_from_closes(hist, log_returns=True)
                    if len(rets) >= 10:
                        half = max(2, len(rets) // 2)
                        v_base = rolling_volatility(rets[:half], window=max(2, len(rets[:half]) - 1))
                        v_now = rolling_volatility(rets[half:], window=max(2, len(rets[half:]) - 1))
                        tail = hist[-min(10, len(hist)) :]
                        breakout_up = hist[-1] > sum(tail) / len(tail)
                        q_signals.append(volatility_regime_signal(v_now, max(v_base, 1e-8), breakout_up))
                except (TypeError, ValueError, ArithmeticError):
                    pass

            if q_signals:
                n = len(q_signals)
                if n >= 4:
                    wts = [0.18, 0.34, 0.28, 0.20]
                elif n == 3:
                    wts = [0.35, 0.38, 0.27]
                elif n == 2:
                    wts = [0.52, 0.48]
                else:
                    wts = [1.0]
                q_out = combine_quant_signals(q_signals, weights=wts[:n])
                qmag = (0.52 if has_returns_core else 0.38) * float(q_out.get("confidence", 0.0) or 0.0)
                qa = str(q_out.get("action", "HOLD")).upper()
                if qa == "BUY":
                    score += qmag
                elif qa == "SELL":
                    score -= qmag
                reasoning.append(
                    f"Quant fusion -> {qa} (conf={float(q_out.get('confidence', 0.0) or 0.0):.3f})."
                )
                for qr in (q_out.get("reasoning") or [])[:5]:
                    if qr not in reasoning:
                        reasoning.append(str(qr))

            if bu is not None and bl is not None and bu > bl:
                band_pos = (price - bl) / (bu - bl)
                reasoning.append(f"Bollinger position in band: {band_pos*100:.1f}% from lower to upper.")
                if band_pos > 0.92:
                    score -= 0.12
                    reasoning.append("Price near upper Bollinger -> fade-long / caution on buys.")
                elif band_pos < 0.08:
                    score += 0.08
                    reasoning.append("Price near lower Bollinger -> bounce risk / caution on shorts.")

            # Conflict: strong RSI overbought + buy brain (levels from external config when set)
            rob = float(ext["rsi_overbought"])
            ros = float(ext["rsi_oversold"])
            if rsi > rob and brain_sig == "buy":
                score -= 0.1
                reasoning.append("RSI overbought vs buy signal -> dampen conviction.")
            if rsi < ros and brain_sig == "sell":
                score += 0.1
                reasoning.append("RSI oversold vs sell signal -> dampen conviction.")

            if has_returns_core and fv is not None:
                regime_pack = regime_pack_early
                if regime_pack is None:
                    regime_pack = classify_regime_from_features(
                        float(fv.get("volatility", 0.0) or 0.0),
                        float(fv.get("trend_strength", 0.0) or 0.0),
                        float(fv.get("z_score", 0.0) or 0.0),
                    )
                reasoning.append(
                    f"MIA regime: {regime_pack['regime']} (conf={float(regime_pack['confidence']):.2f})."
                )
                conf_pre = _clamp01(abs(score) * 1.15 + 0.12)
                vol_r = max(abs(float(fv.get("volatility", 0.0) or 0.0)), 1e-6)
                dd_r = max(abs(float(fv.get("drawdown", 0.0) or 0.0)), 1e-4)
                thr = float(ext["score_threshold"])
                pseudo = {
                    "final_signal": float(score),
                    "confidence": conf_pre,
                    "action": "WAIT",
                    "disagreement": False,
                    "dominant_strategy": "TREND",
                    "thresholds": {},
                }
                r_en = risk_weighted_decision(
                    pseudo,
                    expected_return=float(score),
                    confidence=conf_pre,
                    volatility=vol_r,
                    drawdown_risk=dd_r,
                    sharpe=float(fv.get("sharpe", 0.0) or 0.0),
                    regime=str(regime_pack.get("regime", "TREND")),
                    drawdown_delta=0.0,
                    buy_threshold=thr,
                    sell_threshold=-thr,
                )
                act = str(r_en.get("action", "WAIT")).upper()
                if act == "BUY":
                    signal = "BUY"
                elif act == "SELL":
                    signal = "SELL"
                else:
                    signal = "HOLD"
                cal = mia_calibrate_confidence(float(r_en.get("confidence", conf_pre) or conf_pre), mode=exe_mode)
                confidence = _clamp01(float(cal.get("calibrated", conf_pre)))
                reasoning.append(
                    f"Risk-weighted score {float(r_en.get('risk_adjusted_score', 0.0)):.3f}; "
                    f"calibrated conf {confidence:.2f} (raw {float(cal.get('raw', confidence)):.2f})."
                )
            else:
                thr = float(ext["score_threshold"])
                if score > thr:
                    signal = "BUY"
                elif score < -thr:
                    signal = "SELL"
                else:
                    signal = "HOLD"

                confidence = _clamp01(abs(score) * 1.15 + 0.12)
                if signal == "HOLD":
                    confidence = _clamp01(max(0.15, confidence * 0.65))

        else:
            trend = "hold"
            if signal == "BUY":
                trend = "up"
            elif signal == "SELL":
                trend = "down"
            ema_feat = "up" if (trend == "up" or (trend == "hold" and rsi >= 50)) else "down"
            scenario = (
                str(regime_pack_early.get("regime", scenario_pre))
                if regime_pack_early
                else str(scenario_pre)
            )

        vol_proxy = 0.0
        if has_returns_core and fv is not None:
            vol_proxy = float(
                max(0.0, min(1.0, abs(float(fv.get("volatility", 0.0) or 0.0)) * 6.0))
            )
        entry_q_est = _clamp01(abs(float(score)) * 0.55 + 0.2)
        fv_dict: dict[str, Any] | None = fv if isinstance(fv, dict) else None
        learn_vec = build_feature_vector_from_external_payload(
            payload,
            signal_hint=signal,
            fv_dict=fv_dict,
            predicted_regime=pred_regime_agent,
        )
        p_override = _p_win_override_from_payload(payload)
        if p_override is not None:
            p_win = float(p_override)
            reasoning.append(f"P(win) from agent payload: {p_win:.3f}.")
        else:
            p_win = predict_pwin_probability(
                mode=exe_mode,
                feature_vector=learn_vec,
                entry_quality=entry_q_est,
                predicted_regime=pred_regime_agent,
                strategy="EXTERNAL",
                volatility_proxy=vol_proxy,
                drawdown_proxy=0.0,
                stability_proxy=0.55 if not regime_uncertain else 0.42,
            )
            reasoning.append(f"P(win) from brain model ({exe_mode}): {p_win:.3f}.")

        if pred_regime_agent is not None:
            reasoning.append(f"Agent predicted regime: {pred_regime_agent}.")
        else:
            reasoning.append(
                "Agent regime: null/missing — conservative damp on confidence and sizing (uniform prior)."
            )

        base_conf = _clamp01(float(confidence))
        if regime_uncertain:
            base_conf = _clamp01(base_conf * 0.82)
            reasoning.append("Regime-unknown damp: base confidence ×0.82 before learning fusion.")

        policy_sc = _clamp01(
            policy_score_for_signal(learn_vec, exe_mode, signal)
        )
        reasoning.append(
            f"RL policy score ({exe_mode}, non-override): {policy_sc:.3f} "
            f"(min-samples gate may neutralize)."
        )

        final_score = _clamp01(base_conf * 0.4 + p_win * 0.3 + policy_sc * 0.3)
        reasoning.append(
            f"Fused score (0.4·conf + 0.3·p(win) + 0.3·policy): {final_score:.3f} "
            f"(base {base_conf:.3f})."
        )

        confidence = final_score
        cal_out = mia_calibrate_confidence(confidence, mode=exe_mode)
        confidence = _clamp01(float(cal_out.get("calibrated", confidence)))
        reasoning.append(
            f"Confidence calibration ({cal_out.get('method', '?')}): "
            f"{float(cal_out.get('raw', final_score)):.3f} → {confidence:.3f}."
        )

        min_c = effective_min_confidence_to_buy(ext, exe_mode)
        if min_c > 0.0 and signal in ("BUY", "SELL") and confidence < min_c:
            signal = "HOLD"
            reasoning.append(
                f"minConfidenceToBuy gate: calibrated {confidence:.3f} < {min_c:.3f} ({exe_mode}) → WAIT."
            )

        pt = float(ext.get("pwin_threshold") or 0.0)
        if pt > 0.0 and signal in ("BUY", "SELL") and float(p_win) < pt:
            signal = "HOLD"
            reasoning.append(
                f"pwinThreshold gate: P(win) {float(p_win):.3f} < {pt:.3f} → WAIT."
            )

        if ext.get("block_buys") and signal == "BUY":
            signal = "HOLD"
            reasoning.append("External config: blockBuys — buy suppressed.")
        if ext.get("block_sells") and signal == "SELL":
            signal = "HOLD"
            reasoning.append("External config: blockSells — sell suppressed.")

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

        decision_regime = (
            str(regime_pack_early.get("regime", scenario)) if regime_pack_early else str(scenario)
        )
        out = {
            "signal": signal,
            "confidence": round(confidence, 4),
            "reasoning": reasoning[:48],
            "_p_win": p_win,
            "_regime_uncertain": regime_uncertain,
            "_decision_regime": decision_regime,
        }
        out.update(ma_tags)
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


def _finalize_external_dict(
    *,
    sym: str | None,
    signal: str,
    confidence: float,
    reasoning: list[str],
    iq: dict[str, Any],
    state: dict[str, Any] | None,
    metadata: dict[str, Any] | None = None,
    decision_pwin: float = 0.5,
    decision_regime: str = "",
) -> dict[str, Any]:
    """
    market_data → … → TP/SL decision: full adaptive TP/SL only for confident BUY/SELL;
    otherwise tp=0 and baseline sl so the agent can apply its own adaptive stack.
    """
    reasons = list(reasoning)
    tp, sl, full_tpsl = resolve_external_tp_sl_for_api(
        sym,
        state,
        trade_grade=str(iq.get("tradeGrade") or "C"),
        signal=signal,
        confidence=float(confidence),
    )
    if not full_tpsl:
        reasons.append(
            "TP/SL: brain defers take-profit (tp=0); stop-loss from config baseline only; "
            "agent may apply adaptive TP/SL or defaults."
        )
    merged: dict[str, Any] = {
        "signal": signal,
        "confidence": confidence,
        "reasoning": reasons,
        **iq,
        "tp": tp,
        "sl": sl,
        "version": MIA_EXTERNAL_DECISION_API_VERSION,
        "pwin": float(max(0.0, min(1.0, decision_pwin))),
        "regime": str(decision_regime or "")[:128],
    }
    if metadata is not None:
        merged["metadata"] = metadata
    return validate_external_decision(merged)


def safe_external_decision(payload: dict[str, Any]) -> dict[str, Any]:
    """Always returns validate_external_decision-shaped dict; never raises."""
    sym: str | None = None
    payload = dict(payload) if isinstance(payload, dict) else {}
    if payload:
        payload, ext, _ = prepare_external_request_payload(payload)
    else:
        ext = clamp_external_request_config(None)
    try:
        sym = str(payload.get("symbol") or "").strip() or None if payload else None
        state = load_sim_state()
        effective_state = apply_external_config_overlay(state, ext)
        out = compute_external_decision(payload)
        p_win = 0.5
        regime_uncertain = False
        ma_pos_f = 1.0
        strategy_agent_meta = ""
        if not isinstance(out, dict):
            iq = merge_api_quality_fields(sym, effective_state)
            iq = apply_external_position_cap(iq, ext)
            md = default_decision_metadata(config_used=config_used_for_api(ext))
            return _finalize_external_dict(
                sym=sym,
                signal="HOLD",
                confidence=0.0,
                reasoning=list(_FALLBACK["reasoning"]),
                iq=iq,
                state=effective_state,
                metadata=md,
                decision_pwin=0.5,
                decision_regime="",
            )
        decision_regime = ""
        if isinstance(out, dict):
            try:
                p_win = float(out.pop("_p_win", 0.5) or 0.5)
            except (TypeError, ValueError):
                p_win = 0.5
            p_win = _clamp01(max(0.0, min(1.0, p_win)))
            regime_uncertain = bool(out.pop("_regime_uncertain", False))
            try:
                ma_pos_f = float(out.pop("_multi_agent_position_factor", 1.0) or 1.0)
            except (TypeError, ValueError):
                ma_pos_f = 1.0
            ma_pos_f = max(0.05, min(1.0, ma_pos_f))
            strategy_agent_meta = str(out.pop("_selected_strategy_agent", "") or "")[:64]
            out.pop("_secondary_strategy_agent", None)
            out.pop("_multi_agent_grade", None)
            decision_regime = str(out.pop("_decision_regime", "") or "")
        sig = str(out.get("signal", "HOLD")).upper()
        if sig not in {"BUY", "SELL", "HOLD", "WAIT"}:
            sig = "HOLD"
        conf = _num(out.get("confidence"), 0.0)
        if conf is None:
            conf = 0.0
        conf = _clamp01(float(conf))
        reasons = out.get("reasoning")
        if not isinstance(reasons, list):
            reasons = [str(reasons)] if reasons is not None else []
        reasons = [str(x) for x in reasons][:48]
        iq = merge_api_quality_fields(sym, effective_state)
        exe_safe = _execution_mode_from_payload(payload) if isinstance(payload, dict) else "SIM"
        min_c = effective_min_confidence_to_buy(ext, exe_safe)
        if min_c > 0.0 and sig in ("BUY", "SELL"):
            if conf < min_c:
                sig = "HOLD"
                reasons = list(reasons) + [
                    f"External config: min confidence to buy ({exe_safe}) not met; deferred to WAIT."
                ]
        pt = float(ext.get("pwin_threshold") or 0.0)
        if pt > 0.0 and sig in ("BUY", "SELL") and p_win < pt:
            sig = "HOLD"
            reasons = list(reasons) + [
                f"External config: P(win) {p_win:.3f} < pwinThreshold {pt:.3f} → WAIT."
            ]
        if sig in ("BUY", "SELL"):
            iq = apply_learning_aware_quality_adjustments(
                iq,
                ext,
                signal=sig,
                p_win=p_win,
                final_score=conf,
                regime_uncertain=regime_uncertain,
            )
        if sig in ("BUY", "SELL") and ma_pos_f < 0.999:
            iq = dict(iq)
            try:
                pos = float(iq.get("positionSize", 0.0) or 0.0)
            except (TypeError, ValueError):
                pos = 0.0
            iq["positionSize"] = round(max(0.0, min(1.0, pos * ma_pos_f)), 6)
        iq = apply_external_position_cap(iq, ext)
        if float(ext.get("min_entry_quality") or 0) > 0 and sig in ("BUY", "SELL"):
            try:
                eq = float(iq.get("entryQuality", 0.0) or 0.0)
            except (TypeError, ValueError):
                eq = 0.0
            if eq < float(ext["min_entry_quality"]):
                sig = "HOLD"
                reasons = list(reasons) + [
                    "External config: minEntryQuality not met; deferred to WAIT."
                ]
        if sig not in ("BUY", "SELL"):
            iq = dict(iq)
            iq["positionSize"] = 0.0

        pred_reg_md = _predicted_regime_from_payload(payload) if isinstance(payload, dict) else None
        regime_for_api = str(decision_regime or pred_reg_md or "")
        md = default_decision_metadata(
            pwin=p_win,
            regime=regime_for_api,
            config_used=config_used_for_api(ext),
            strategy_agent=strategy_agent_meta,
        )
        return _finalize_external_dict(
            sym=sym,
            signal=sig,
            confidence=conf,
            reasoning=reasons,
            iq=iq,
            state=effective_state,
            metadata=md,
            decision_pwin=p_win,
            decision_regime=regime_for_api,
        )
    except Exception as exc:
        logger.exception("safe_external_decision: %s", exc)
        sym_e = sym
        if sym_e is None and payload:
            sym_e = str(payload.get("symbol") or "").strip() or None
        st = load_sim_state()
        effective = apply_external_config_overlay(st, ext)
        iq = merge_api_quality_fields(sym_e, effective)
        iq = apply_external_position_cap(iq, ext)
        md = default_decision_metadata(config_used=config_used_for_api(ext))
        return _finalize_external_dict(
            sym=sym_e,
            signal="HOLD",
            confidence=0.0,
            reasoning=[format_safe_fallback_reason("error in decision engine")],
            iq=iq,
            state=effective,
            metadata=md,
            decision_pwin=0.5,
            decision_regime="",
        )
