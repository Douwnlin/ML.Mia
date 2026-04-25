"""
Optional HTTP `config` for POST /api/external/decision.

Soft constraints only: values are clamped, merged with sim runtime_config for TP/SL,
and used to cap / filter decisions — core logic still runs first.

Recognized keys (camelCase or snake_case):

- maxPositionSize / max_position_size — cap positionSize [0,1]; default 1 (no cap)
- positionSizeMultiplier / position_size_multiplier — scales size after cap [0.15, 1.5]
- minTradeConfidence / min_trade_confidence — BUY|SELL need this confidence or → WAIT
- minEntryQuality / min_entry_quality — BUY|SELL need entryQuality ≥ this or → WAIT
- scoreThreshold / score_threshold — directional score gate [0.05, 0.5]; default 0.2
- meanReversionZ / mean_reversion_z — quant mean-reversion entry band [1, 3.5]
- momentumThreshold / momentum_threshold — momentum_signal threshold
- rsiOverbought / rsi_overbought, rsiOversold / rsi_oversold — conflict damping levels
- takeProfitPct / take_profit_pct, stopLossPct / stop_loss_pct — runtime TP/SL overlay (fractions)
- tpslAdaptiveEnabled / tpsl_adaptive_enabled — optional adaptive TP/SL toggle overlay
- riskPerTradePct / risk_per_trade_pct, sizeMultiplier / size_multiplier,
  confidenceThreshold / confidence_threshold — runtime_config overlays (clamped)
- blockBuys / block_buys, blockSells / block_sells — force flat on that direction
- minConfidenceToBuyPaper / min_confidence_to_buy_paper — hard min for BUY|SELL in SIM/PAPER (0–1)
- minConfidenceToBuyLive / min_confidence_to_buy_live — hard min for LIVE (0–1)
- autoConfigEnabled / auto_config_enabled — when false, brain forces WAIT (no directional trades)
- autoConfigAggressiveness / auto_config_aggressiveness — scales risk-aware position sizing (0.25–2.0, default 1)
- multiAgentEnabled / multi_agent_enabled — run strategy agent stack (default true)
- multiAgentMode / multi_agent_mode — best | top2 (default best)
- multiAgentMinAgentConfidence / multi_agent_min_agent_confidence — drop agents below this raw conf (default 0.18)
- multiAgentMinSelectionScore / multi_agent_min_selection_score — HOLD if best score below (default 0.28)
- minConfidenceToBuy / min_confidence_to_buy — extra floor on top of paper/live mins (0–1; 0 = off)
- pwinThreshold / pwin_threshold — if > 0, BUY|SELL require model P(win) ≥ this or → WAIT
"""

from __future__ import annotations

import math
from typing import Any, Mapping

from core.agent_learning import normalize_learning_mode
from core.config_runtime import clamp_runtime_config, default_runtime_config
from core.entry_quality import final_trade_grade


def _finite(x: Any, default: float = 0.0) -> float:
    try:
        v = float(x)
        return v if math.isfinite(v) else default
    except (TypeError, ValueError):
        return default


def _boolish(x: Any, default: bool = False) -> bool:
    if x is None:
        return default
    if isinstance(x, bool):
        return x
    if isinstance(x, (int, float)):
        return bool(x)
    s = str(x).strip().lower()
    if s in ("1", "true", "yes", "on"):
        return True
    if s in ("0", "false", "no", "off", ""):
        return False
    return default


def config_used_for_api(ext: Mapping[str, Any] | None) -> dict[str, Any]:
    """
    Stable, JSON-serializable view of clamped request config for decision metadata (UI sync).
    """
    if not ext:
        return {}
    out: dict[str, Any] = {}
    for k in sorted(ext.keys()):
        v = ext[k]
        if isinstance(v, bool):
            out[str(k)] = v
        elif isinstance(v, (int, float)) and math.isfinite(float(v)):
            out[str(k)] = float(v) if isinstance(v, float) else int(v)
        elif v is None:
            out[str(k)] = None
        else:
            out[str(k)] = str(v)[:256]
    return out


def prepare_external_request_payload(payload: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any], list[str]]:
    """
    `shared/config.schema.json` → coalesce types → `clamp_external_request_config`.
    Mutates `payload["config"]` to the coerced dict. Returns (payload, ext, schema_errors).
    """
    from core.contract_json_schema import coalesce_external_config

    coerced, errors = coalesce_external_config(payload.get("config"))
    p = {**payload, "config": coerced}
    return p, clamp_external_request_config(coerced), errors


def clamp_external_request_config(raw: Any) -> dict[str, Any]:
    """
    Normalize client `config` object. Unknown keys ignored.

    Returns a dict with stable keys (snake_case) for internal use.
    None / missing `raw` → defaults (no effective constraint beyond brain defaults).
    """
    d: Mapping[str, Any] = raw if isinstance(raw, dict) else {}

    def pick(*keys: str) -> Any:
        for k in keys:
            if k in d and d[k] is not None:
                return d[k]
        return None

    max_position_size = _finite(pick("maxPositionSize", "max_position_size"), 1.0)
    max_position_size = float(max(0.0, min(max_position_size, 1.0)))
    if max_position_size <= 0.0:
        max_position_size = 1.0

    position_size_multiplier = _finite(pick("positionSizeMultiplier", "position_size_multiplier"), 1.0)
    position_size_multiplier = float(max(0.15, min(position_size_multiplier, 1.5)))

    min_trade_confidence = _finite(pick("minTradeConfidence", "min_trade_confidence"), 0.0)
    min_trade_confidence = float(max(0.0, min(min_trade_confidence, 1.0)))

    min_entry_quality = _finite(pick("minEntryQuality", "min_entry_quality"), 0.0)
    min_entry_quality = float(max(0.0, min(min_entry_quality, 1.0)))

    score_threshold = _finite(pick("scoreThreshold", "score_threshold"), 0.2)
    score_threshold = float(max(0.05, min(score_threshold, 0.5)))

    mean_reversion_z = _finite(pick("meanReversionZ", "mean_reversion_z"), 2.0)
    mean_reversion_z = float(max(1.0, min(mean_reversion_z, 3.5)))

    momentum_threshold = _finite(pick("momentumThreshold", "momentum_threshold"), 0.0002)
    momentum_threshold = float(max(0.00005, min(momentum_threshold, 0.01)))

    rsi_overbought = _finite(pick("rsiOverbought", "rsi_overbought"), 72.0)
    rsi_overbought = float(max(55.0, min(rsi_overbought, 90.0)))
    rsi_oversold = _finite(pick("rsiOversold", "rsi_oversold"), 28.0)
    rsi_oversold = float(max(10.0, min(rsi_oversold, 45.0)))
    if rsi_oversold >= rsi_overbought:
        rsi_oversold = min(rsi_oversold, rsi_overbought - 5.0)

    # Optional runtime_config overlays (None = do not override persisted sim config)
    tp_raw = pick("takeProfitPct", "take_profit_pct")
    sl_raw = pick("stopLossPct", "stop_loss_pct")
    take_profit_pct = None if tp_raw is None else float(max(0.0, min(_finite(tp_raw, 0.0), 0.5)))
    stop_loss_pct = None if sl_raw is None else float(max(0.001, min(_finite(sl_raw, 0.02), 0.35)))

    tpsl_adapt_raw = pick("tpslAdaptiveEnabled", "tpsl_adaptive_enabled")
    tpsl_adaptive_enabled = None if tpsl_adapt_raw is None else _boolish(tpsl_adapt_raw, False)

    risk_raw = pick("riskPerTradePct", "risk_per_trade_pct")
    risk_per_trade_pct = None if risk_raw is None else float(max(0.0001, min(_finite(risk_raw, 0.01), 0.2)))

    sm_raw = pick("sizeMultiplier", "size_multiplier")
    size_multiplier = None if sm_raw is None else float(max(0.15, min(_finite(sm_raw, 1.0), 1.5)))

    ct_raw = pick("confidenceThreshold", "confidence_threshold")
    confidence_threshold = None if ct_raw is None else float(max(0.5, min(_finite(ct_raw, 0.7), 0.95)))

    block_buys = _boolish(pick("blockBuys", "block_buys"), False)
    block_sells = _boolish(pick("blockSells", "block_sells"), False)

    auto_config_enabled = _boolish(pick("autoConfigEnabled", "auto_config_enabled"), True)

    min_c_paper = _finite(pick("minConfidenceToBuyPaper", "min_confidence_to_buy_paper"), 0.0)
    min_c_paper = float(max(0.0, min(min_c_paper, 1.0)))
    min_c_live = _finite(pick("minConfidenceToBuyLive", "min_confidence_to_buy_live"), 0.0)
    min_c_live = float(max(0.0, min(min_c_live, 1.0)))

    auto_agg = _finite(pick("autoConfigAggressiveness", "auto_config_aggressiveness"), 1.0)
    auto_agg = float(max(0.25, min(auto_agg, 2.0)))

    multi_agent_enabled = _boolish(pick("multiAgentEnabled", "multi_agent_enabled"), True)
    mam = str(pick("multiAgentMode", "multi_agent_mode") or "best").strip().lower()
    if mam not in ("best", "top2"):
        mam = "best"
    ma_mac = _finite(pick("multiAgentMinAgentConfidence", "multi_agent_min_agent_confidence"), 0.18)
    ma_mac = float(max(0.05, min(ma_mac, 0.55)))
    ma_mss = _finite(pick("multiAgentMinSelectionScore", "multi_agent_min_selection_score"), 0.28)
    ma_mss = float(max(0.12, min(ma_mss, 0.55)))

    min_buy_any = pick("minConfidenceToBuy", "min_confidence_to_buy")
    min_confidence_to_buy = 0.0 if min_buy_any is None else float(max(0.0, min(_finite(min_buy_any, 0.0), 1.0)))

    pt_raw = pick("pwinThreshold", "pwin_threshold")
    pwin_threshold = 0.0 if pt_raw is None else float(max(0.0, min(_finite(pt_raw, 0.0), 1.0)))

    return {
        "max_position_size": max_position_size,
        "position_size_multiplier": position_size_multiplier,
        "min_trade_confidence": min_trade_confidence,
        "min_entry_quality": min_entry_quality,
        "min_confidence_to_buy_paper": min_c_paper,
        "min_confidence_to_buy_live": min_c_live,
        "auto_config_enabled": auto_config_enabled,
        "auto_config_aggressiveness": auto_agg,
        "score_threshold": score_threshold,
        "mean_reversion_z": mean_reversion_z,
        "momentum_threshold": momentum_threshold,
        "rsi_overbought": rsi_overbought,
        "rsi_oversold": rsi_oversold,
        "take_profit_pct": take_profit_pct,
        "stop_loss_pct": stop_loss_pct,
        "tpsl_adaptive_enabled": tpsl_adaptive_enabled,
        "risk_per_trade_pct": risk_per_trade_pct,
        "size_multiplier": size_multiplier,
        "confidence_threshold": confidence_threshold,
        "block_buys": block_buys,
        "block_sells": block_sells,
        "multi_agent_enabled": multi_agent_enabled,
        "multi_agent_mode": mam,
        "multi_agent_min_agent_confidence": ma_mac,
        "multi_agent_min_selection_score": ma_mss,
        "min_confidence_to_buy": min_confidence_to_buy,
        "pwin_threshold": pwin_threshold,
    }


def effective_min_confidence_to_buy(ext: Mapping[str, Any] | None, execution_mode: str | None) -> float:
    """
    Hard BUY|SELL confidence floor: mode-specific min when set, combined with legacy minTradeConfidence (max),
    then raised by optional min_confidence_to_buy (minConfidenceToBuy) when > 0.
    """
    ext = ext or {}
    m = normalize_learning_mode(execution_mode)
    if m == "LIVE":
        spec = float(ext.get("min_confidence_to_buy_live") or 0.0)
    else:
        spec = float(ext.get("min_confidence_to_buy_paper") or 0.0)
    legacy = float(ext.get("min_trade_confidence") or 0.0)
    base = float(max(0.0, min(max(spec, legacy), 1.0)))
    floor = float(ext.get("min_confidence_to_buy") or 0.0)
    floor = max(0.0, min(floor, 1.0))
    return float(max(base, floor))


_GRADE_ORDER = ("C", "B", "A", "A+")


def apply_learning_aware_quality_adjustments(
    iq: dict[str, Any],
    ext: Mapping[str, Any] | None,
    *,
    signal: str,
    p_win: float,
    final_score: float,
    regime_uncertain: bool,
) -> dict[str, Any]:
    """
    Scale position for directional trades using p(win) and auto-config aggressiveness;
    damp size when regime is unknown; nudge trade grade from combined score.
    """
    ext = ext or {}
    out = dict(iq)
    sig = str(signal or "WAIT").upper()
    if sig == "HOLD":
        sig = "WAIT"
    pw = float(max(0.0, min(p_win, 1.0)))
    fs = float(max(0.0, min(final_score, 1.0)))
    agg = float(max(0.25, min(float(ext.get("auto_config_aggressiveness") or 1.0), 2.0)))

    try:
        eq0 = float(out.get("entryQuality", 0.0) or 0.0)
    except (TypeError, ValueError):
        eq0 = 0.0
    grade, _blend = final_trade_grade(eq0, fs, pw)
    if grade not in _GRADE_ORDER:
        grade = "C"
    g_idx = _GRADE_ORDER.index(grade)
    if regime_uncertain and sig in ("BUY", "SELL"):
        g_idx = min(g_idx, _GRADE_ORDER.index("B"))

    out["tradeGrade"] = _GRADE_ORDER[g_idx]

    if sig in ("BUY", "SELL"):
        try:
            pos = float(out.get("positionSize", 0.0) or 0.0)
        except (TypeError, ValueError):
            pos = 0.0
        pos = max(0.0, min(pos * pw * agg, 1.0))
        if regime_uncertain:
            pos *= 0.65
        out["positionSize"] = round(pos, 6)
        eq = float(out.get("entryQuality", 0.0) or 0.0)
        out["entryQuality"] = round(max(0.0, min(0.5 * eq + 0.5 * fs, 1.0)), 6)

    return out


def apply_external_config_overlay(state: dict[str, Any] | None, ext: Mapping[str, Any] | None) -> dict[str, Any]:
    """
    Shallow copy of sim state with runtime_config merged from clamped external overlays.
    """
    ext = ext or {}
    st: dict[str, Any] = dict(state) if isinstance(state, dict) else {}
    base: dict[str, Any]
    if isinstance(st.get("runtime_config"), dict):
        base = dict(st["runtime_config"])
    else:
        base = dict(default_runtime_config())

    if ext.get("take_profit_pct") is not None:
        base["take_profit_pct"] = ext["take_profit_pct"]
    if ext.get("stop_loss_pct") is not None:
        base["stop_loss_pct"] = ext["stop_loss_pct"]
    if ext.get("tpsl_adaptive_enabled") is not None:
        base["tpsl_adaptive_enabled"] = ext["tpsl_adaptive_enabled"]
    if ext.get("risk_per_trade_pct") is not None:
        base["risk_per_trade_pct"] = ext["risk_per_trade_pct"]
    if ext.get("size_multiplier") is not None:
        base["size_multiplier"] = ext["size_multiplier"]
    if ext.get("confidence_threshold") is not None:
        base["confidence_threshold"] = ext["confidence_threshold"]

    st["runtime_config"] = clamp_runtime_config(base)
    return st


def apply_external_position_cap(iq: dict[str, Any], ext: Mapping[str, Any] | None) -> dict[str, Any]:
    """Cap and scale positionSize; ext from clamp_external_request_config."""
    if not ext:
        return iq
    out = dict(iq)
    try:
        pos = float(out.get("positionSize", 0.0) or 0.0)
    except (TypeError, ValueError):
        pos = 0.0
    pos = max(0.0, min(pos, float(ext.get("max_position_size", 1.0))))
    pos = max(0.0, min(pos * float(ext.get("position_size_multiplier", 1.0)), 1.0))
    out["positionSize"] = round(pos, 6)
    return out
