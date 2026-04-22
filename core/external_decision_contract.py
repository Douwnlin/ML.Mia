"""
Strict wire contract for POST /api/external/decision (Replit / execution agent).

All fields always present; no nulls. Internal pipeline may use HOLD; API exposes WAIT.
"""

from __future__ import annotations

import logging
import math
from typing import Any, Mapping

from core.config_runtime import clamp_runtime_config, default_runtime_config

logger = logging.getLogger(__name__)

# Bump when breaking or adding required fields (agent compatibility).
MIA_EXTERNAL_DECISION_API_VERSION = "1.0"


def summarize_external_payload(raw: Mapping[str, Any] | None) -> dict[str, Any]:
    """Compact payload for logs (avoid huge closes/history arrays)."""
    if not isinstance(raw, dict):
        return {}
    out: dict[str, Any] = {}
    for k, v in raw.items():
        if k in ("closes", "history") and isinstance(v, list):
            out[k] = f"<{len(v)} values>"
        else:
            out[k] = v
    return out

_TP_MAX = 0.5
_SL_MIN = 0.001
_SL_MAX = 0.35


def _finite(x: Any, default: float = 0.0) -> float:
    try:
        v = float(x)
        return v if math.isfinite(v) else default
    except (TypeError, ValueError):
        return default


def _clamp01(x: float) -> float:
    return float(max(0.0, min(1.0, x)))


def external_regime_hint(symbol: str | None, state: dict[str, Any] | None) -> str:
    """Scenario/regime string for adaptive TP/SL when symbol matches primary allocation."""
    if not state:
        return "TREND"
    sym = str(symbol or "").strip().replace("/", "-")
    ar = state.get("auto_response_snapshot") or {}
    meta = ar.get("meta_allocation") if isinstance(ar.get("meta_allocation"), dict) else {}
    primary = str(meta.get("symbol", "") or "").strip().replace("/", "-")
    if primary and primary == sym:
        ens = ar.get("ensemble") if isinstance(ar.get("ensemble"), dict) else {}
        r = str(ens.get("scenario") or "TREND").strip().upper()
        return r if r else "TREND"
    return "TREND"


def resolve_external_tp_sl(
    symbol: str | None,
    state: dict[str, Any] | None,
    *,
    trade_grade: str,
) -> tuple[float, float]:
    """
    TP/SL as decimal fractions of price move (e.g. 0.02 = 2%), aligned with runtime_config
    take_profit_pct / stop_loss_pct and optional adaptive suggestion.
    """
    rc = dict(default_runtime_config())
    if state and isinstance(state.get("runtime_config"), dict):
        rc = clamp_runtime_config(state["runtime_config"])
    tp = _finite(rc.get("take_profit_pct"), 0.0)
    sl = _finite(rc.get("stop_loss_pct"), 0.02)
    if sl <= 0.0:
        sl = 0.02

    if bool(rc.get("tpsl_adaptive_enabled", False)):
        try:
            from core.exit_optimization import resolve_adaptive_tpsl_for_entry

            g = str(trade_grade or "").strip() or None
            reg = external_regime_hint(symbol, state)
            tpa, sla = resolve_adaptive_tpsl_for_entry(rc, trade_grade=g, market_regime=reg)
            if tpa is not None:
                tp = float(tpa)
            if sla is not None:
                sl = float(sla)
        except Exception as exc:
            logger.debug("resolve_external_tp_sl adaptive skip: %s", exc)

    tp = float(max(0.0, min(tp, _TP_MAX)))
    sl = float(max(_SL_MIN, min(sl, _SL_MAX)))
    return tp, sl


def validate_external_decision(d: Mapping[str, Any]) -> dict[str, Any]:
    """
    Enforce external API schema: fix missing/invalid fields, clamp ranges, normalize signal (HOLD→WAIT).
    Never raises; always returns a complete dict suitable for ExternalDecisionResponse.model_validate.
    """
    raw_sig = str(d.get("signal", "WAIT")).strip().upper()
    if raw_sig == "HOLD":
        raw_sig = "WAIT"
    if raw_sig not in ("BUY", "SELL", "WAIT"):
        raw_sig = "WAIT"

    conf = _clamp01(_finite(d.get("confidence"), 0.0))
    eq = _clamp01(_finite(d.get("entryQuality"), 0.0))
    pos = _clamp01(_finite(d.get("positionSize"), 0.0))

    grade = str(d.get("tradeGrade") or "C").strip().upper()
    if grade not in ("A+", "A", "B", "C"):
        grade = "C"

    tp = _finite(d.get("tp"), 0.0)
    sl = _finite(d.get("sl"), 0.02)
    tp = float(max(0.0, min(tp, _TP_MAX)))
    sl = float(max(_SL_MIN, min(sl, _SL_MAX)))

    reasons = d.get("reasoning")
    if not isinstance(reasons, list):
        reasons = [str(reasons)] if reasons is not None else []
    reasons = [str(x) for x in reasons if x is not None][:48]
    if not reasons:
        reasons = ["No reasoning provided."]

    ver = str(d.get("version") or MIA_EXTERNAL_DECISION_API_VERSION).strip() or MIA_EXTERNAL_DECISION_API_VERSION

    out = {
        "signal": raw_sig,
        "confidence": round(conf, 6),
        "entryQuality": round(eq, 6),
        "tradeGrade": grade,
        "positionSize": round(pos, 6),
        "tp": round(tp, 6),
        "sl": round(sl, 6),
        "reasoning": reasons,
        "version": ver,
    }
    return out
