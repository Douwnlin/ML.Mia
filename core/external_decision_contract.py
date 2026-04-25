"""
Strict wire contract for POST /api/external/decision (Replit / execution agent).

All fields always present; no nulls. Internal pipeline may use HOLD; API exposes WAIT (never HOLD).

TP/SL (fractions of price, not percent):
- Confident directional signal (BUY/SELL + confidence >= MIA_EXTERNAL_TPSL_CONFIDENCE_MIN):
  full resolve (runtime config + optional adaptive overlay).
- Otherwise (WAIT, low confidence, errors): tp=0 defers take-profit to the agent; sl is
  config baseline only (no adaptive) so the agent can still apply its own adaptive stack.

Agent compatibility: Replit runtime treats tp=0 as “no brain TP override” per precedence rules.
"""

from __future__ import annotations

import logging
import math
from typing import Any, Mapping

from core.config_runtime import clamp_runtime_config, default_runtime_config

logger = logging.getLogger(__name__)

# Bump when breaking or adding required fields (agent compatibility).
MIA_EXTERNAL_DECISION_API_VERSION = "1.1"

# BUY/SELL must meet this calibrated confidence before brain emits adaptive TP/SL overrides.
MIA_EXTERNAL_TPSL_CONFIDENCE_MIN = 0.12

# Agent spec §3: failure / guard paths should expose this prefix for health + log symmetry.
MIA_EXTERNAL_SAFE_FALLBACK_PREFIX = "safe fallback: "


def format_safe_fallback_reason(detail: str) -> str:
    """One reasoning line: 'safe fallback: <reason>'. Idempotent if already prefixed."""
    t = str(detail or "").strip()
    pre = MIA_EXTERNAL_SAFE_FALLBACK_PREFIX.lower()
    if t.lower().startswith(pre):
        return t
    return f"{MIA_EXTERNAL_SAFE_FALLBACK_PREFIX}{t}"


def summarize_external_payload(raw: Mapping[str, Any] | None) -> dict[str, Any]:
    """Compact payload for logs (avoid huge closes/history arrays)."""
    if not isinstance(raw, dict):
        return {}
    out: dict[str, Any] = {}
    for k, v in raw.items():
        if k in ("closes", "history") and isinstance(v, list):
            out[k] = f"<{len(v)} values>"
        elif k == "config" and isinstance(v, dict):
            out[k] = {ck: cv for ck, cv in list(v.items())[:24]}
            if len(v) > 24:
                out[k]["_truncated"] = True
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
    apply_adaptive: bool = True,
) -> tuple[float, float]:
    """
    TP/SL as decimal fractions of price move (e.g. 0.02 = 2%), aligned with runtime_config
    take_profit_pct / stop_loss_pct and optional adaptive suggestion.

    When apply_adaptive is False, skips learned/adaptive overlay (config baselines only).
    """
    rc = dict(default_runtime_config())
    if state and isinstance(state.get("runtime_config"), dict):
        rc = clamp_runtime_config(state["runtime_config"])
    tp = _finite(rc.get("take_profit_pct"), 0.0)
    sl = _finite(rc.get("stop_loss_pct"), 0.02)
    if sl <= 0.0:
        sl = 0.02

    if apply_adaptive and bool(rc.get("tpsl_adaptive_enabled", False)):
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


def external_directional_confident(signal: str, confidence: float) -> bool:
    """True when brain should emit full TP/SL (adaptive allowed); else agent may own TP stack."""
    s = str(signal or "").strip().upper()
    if s == "HOLD":
        s = "WAIT"
    if s not in ("BUY", "SELL"):
        return False
    return _clamp01(_finite(confidence, 0.0)) >= MIA_EXTERNAL_TPSL_CONFIDENCE_MIN


def resolve_external_tp_sl_for_api(
    symbol: str | None,
    state: dict[str, Any] | None,
    *,
    trade_grade: str,
    signal: str,
    confidence: float,
) -> tuple[float, float, bool]:
    """
    Returns (tp, sl, used_full_adaptive_overlay).

    WAIT / low-confidence BUY|SELL → tp=0, baseline sl (no adaptive).
    Confident BUY|SELL → full resolve including adaptive when enabled.
    """
    grade = str(trade_grade or "C").strip() or "C"
    if external_directional_confident(signal, confidence):
        tp, sl = resolve_external_tp_sl(symbol, state, trade_grade=grade, apply_adaptive=True)
        return tp, sl, True
    _, sl = resolve_external_tp_sl(symbol, state, trade_grade=grade, apply_adaptive=False)
    return 0.0, sl, False


def _sanitize_metadata_config(obj: Any) -> dict[str, Any]:
    """Shallow JSON-safe dict for metadata.config_used (no nested mutation of live config)."""
    if not isinstance(obj, dict):
        return {}
    out: dict[str, Any] = {}
    for k, v in list(obj.items())[:64]:
        key = str(k)[:80]
        if isinstance(v, bool):
            out[key] = v
        elif isinstance(v, (int, float)) and math.isfinite(float(v)):
            out[key] = float(v) if isinstance(v, float) else int(v)
        elif v is None:
            out[key] = None
        elif isinstance(v, str):
            out[key] = v[:512]
        else:
            out[key] = str(v)[:256]
    return out


def default_decision_metadata(
    *,
    pwin: float = 0.5,
    regime: str = "",
    config_used: Mapping[str, Any] | None = None,
    strategy_agent: str = "",
) -> dict[str, Any]:
    """Always-complete metadata block for UI ↔ brain sync."""
    return {
        "pwin": round(_clamp01(_finite(pwin, 0.5)), 6),
        "regime": str(regime or "")[:128],
        "config_used": _sanitize_metadata_config(dict(config_used or {})),
        "strategy_agent": str(strategy_agent or "")[:64],
    }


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
    reasons = [str(x) for x in reasons if x is not None][:64]
    if not reasons:
        reasons = ["No reasoning provided."]

    ver = str(d.get("version") or MIA_EXTERNAL_DECISION_API_VERSION).strip() or MIA_EXTERNAL_DECISION_API_VERSION

    meta_in = d.get("metadata")
    if isinstance(meta_in, dict):
        pwin_m = _clamp01(_finite(meta_in.get("pwin"), 0.5))
        regime_m = str(meta_in.get("regime") or "")[:128]
        cfg_m = _sanitize_metadata_config(meta_in.get("config_used"))
        sa_m = str(meta_in.get("strategy_agent") or "")[:64]
        metadata = {
            "pwin": round(pwin_m, 6),
            "regime": regime_m,
            "config_used": cfg_m,
            "strategy_agent": sa_m,
        }
    else:
        metadata = default_decision_metadata()

    pwin_top = _clamp01(_finite(d.get("pwin"), metadata["pwin"]))
    regime_top = str(d.get("regime") or metadata.get("regime") or "")[:128]
    metadata = {
        **metadata,
        "pwin": round(pwin_top, 6),
        "regime": regime_top,
    }

    out = {
        "signal": raw_sig,
        "confidence": round(conf, 6),
        "pwin": round(pwin_top, 6),
        "regime": regime_top,
        "entryQuality": round(eq, 6),
        "tradeGrade": grade,
        "positionSize": round(pos, 6),
        "tp": round(tp, 6),
        "sl": round(sl, 6),
        "reasoning": reasons,
        "metadata": metadata,
        "version": ver,
    }
    try:
        from core.contract_json_schema import assert_decision_matches_contract

        for msg in assert_decision_matches_contract(out):
            logger.debug("%s", msg)
    except Exception:
        pass
    return out
