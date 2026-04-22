"""
UI / agent → brain closed-trade feedback: unified feature extract + learning ingest.

Uses the same `build_feature_vector_from_closed_trade` path as sim P(win) training.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any

from core.agent_learning import on_trade_close
from core.learning_features import MIA_LEARNING_FEATURE_DIM, build_feature_vector_from_closed_trade
from core.persistence import load_sim_state, save_sim_state

logger = logging.getLogger(__name__)


def _coerce_features_json(raw: dict[str, Any]) -> str:
    fj = raw.get("features_json") or raw.get("featuresJson")
    if isinstance(fj, str):
        return fj
    if isinstance(fj, dict):
        return json.dumps(fj)
    entry = raw.get("entryFeatures") or raw.get("entry_features")
    base: dict[str, Any] = {}
    if isinstance(entry, dict):
        base.update(entry)
    for k_src, k_dst in (
        ("entry_quality_score", "entry_quality_score"),
        ("entryQualityScore", "entry_quality_score"),
        ("drawdown_at_entry", "drawdown_at_entry"),
        ("drawdownAtEntry", "drawdown_at_entry"),
        ("system_stability_at_entry", "system_stability_at_entry"),
        ("systemStabilityAtEntry", "system_stability_at_entry"),
        ("volatility_proxy", "volatility_proxy"),
        ("volatilityProxy", "volatility_proxy"),
        ("predicted_confidence", "predicted_confidence"),
        ("predictedConfidence", "predicted_confidence"),
        ("rsi", "rsi"),
        ("macd", "macd"),
        ("macdSignal", "macdSignal"),
    ):
        if k_src in raw and raw[k_src] is not None:
            base[k_dst] = raw[k_src]
    return json.dumps(base) if base else "{}"


def normalize_feedback_trade(raw: dict[str, Any]) -> dict[str, Any]:
    sym = str(raw.get("symbol") or "").strip()
    if not sym:
        raise ValueError("symbol is required")
    side = str(raw.get("side") or "long").strip().lower()
    if side not in ("long", "short"):
        side = "long"
    entry = float(raw.get("entry") or 0.0)
    exit_ = float(raw.get("exit") or raw.get("exit_price") or 0.0)
    ts = raw.get("timestamp")
    if not ts:
        ts = datetime.now(timezone.utc).isoformat()
    return {
        "timestamp": str(ts),
        "symbol": sym,
        "scenario": str(raw.get("scenario") or "UNKNOWN"),
        "strategy": str(raw.get("strategy") or "UI"),
        "side": side,
        "entry": entry,
        "exit": exit_,
        "pnl": float(raw.get("pnl") or 0.0),
        "gross_pnl": float(raw.get("gross_pnl") or raw.get("grossPnl") or raw.get("pnl") or 0.0),
        "fees": float(raw.get("fees") or 0.0),
        "mfe_pct": raw.get("mfe_pct") if raw.get("mfe_pct") is not None else raw.get("mfePct"),
        "mae_pct": raw.get("mae_pct") if raw.get("mae_pct") is not None else raw.get("maePct"),
        "market_regime": raw.get("market_regime") or raw.get("marketRegime"),
        "trade_grade": raw.get("trade_grade") or raw.get("tradeGrade"),
        "execution_mode": str(
            raw.get("execution_mode") or raw.get("executionMode") or "SIM"
        ).upper(),
        "features_json": _coerce_features_json(raw),
    }


def safe_brain_feedback(payload: dict[str, Any] | None) -> dict[str, Any]:
    """Never raises; returns BrainFeedbackResponse-shaped dict."""
    out: dict[str, Any] = {
        "ok": False,
        "ingested_pwin": False,
        "ingested_rl": False,
        "feature_dim": MIA_LEARNING_FEATURE_DIM,
        "message": "",
    }
    if not isinstance(payload, dict):
        out["message"] = "expected JSON object body"
        return out
    try:
        trade = normalize_feedback_trade(payload)
        feat = build_feature_vector_from_closed_trade(trade)
        if len(feat) != MIA_LEARNING_FEATURE_DIM:
            raise ValueError("feature vector dimension mismatch")
        full_close = bool(payload.get("full_close", payload.get("fullClose", True)))
        st = load_sim_state() or {}
        rc = dict(st.get("runtime_config") or {})
        mode = trade.get("execution_mode") or "SIM"
        rc_out = on_trade_close(trade, mode=mode, full_close=full_close, runtime_config=rc)
        save_sim_state(runtime_config=rc_out)
        out["ok"] = True
        out["ingested_pwin"] = True
        out["ingested_rl"] = full_close and trade["side"] in ("long", "short")
        out["message"] = "feedback recorded; datasets updated"
    except Exception as exc:
        logger.exception("brain_feedback: %s", exc)
        out["message"] = str(exc)[:240]
    return out
