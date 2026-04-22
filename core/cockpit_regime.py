"""Regime prediction snapshot for UI (persisted in runtime_config)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from core.config_runtime import clamp_runtime_config
from core.persistence import load_sim_state, save_sim_state
from core.regime_predictor import predict_forward_regime


def rebuild_regime_prediction_snapshot(symbol: str | None = None) -> dict[str, Any]:
    """POST /api/learning/regime-predict/rebuild — fetch OHLCV, run forward regime, persist snapshot."""
    st = load_sim_state() or {}
    sym = str(symbol or st.get("symbol") or "BTC-USD").strip()
    exch_sym = sym.replace("-", "/") if "/" not in sym else sym
    try:
        from data.candles import load_ohlcv

        df = load_ohlcv(exch_sym, timeframe="15m", limit=320)
        if df is None or len(df) < 40:
            return {"ok": False, "error": "insufficient_ohlcv", "snapshot": None}
        pred = predict_forward_regime(df)
    except Exception as exc:
        return {"ok": False, "error": str(exc), "snapshot": None}

    rc = dict(st.get("runtime_config") or {})
    rc["regime_prediction_snapshot"] = {
        "predicted": pred.get("predicted_regime"),
        "confidence": pred.get("confidence"),
        "details": pred.get("details"),
        "reasoning": pred.get("reasoning"),
        "updatedAt": datetime.now(timezone.utc).isoformat(),
        "symbol": sym,
    }
    save_sim_state(
        runtime_config=clamp_runtime_config(rc),
        updated_at=datetime.now(timezone.utc).isoformat(),
    )
    return {"ok": True, "snapshot": rc["regime_prediction_snapshot"]}


def get_regime_prediction_public() -> dict[str, Any]:
    """GET /api/learning/regime-prediction."""
    st = load_sim_state() or {}
    rc = dict(st.get("runtime_config") or {})
    snap = rc.get("regime_prediction_snapshot") if isinstance(rc.get("regime_prediction_snapshot"), dict) else {}
    current = "UNKNOWN"
    vs = st.get("volatility_snapshot") if isinstance(st.get("volatility_snapshot"), dict) else {}
    if vs.get("regime"):
        current = str(vs["regime"])
    details = snap.get("details") if isinstance(snap.get("details"), dict) else {}
    probs = details.get("scores") if isinstance(details.get("scores"), dict) else {}
    return {
        "current": current,
        "predicted": snap.get("predicted"),
        "probabilities": probs,
        "confidence": snap.get("confidence"),
        "updatedAt": snap.get("updatedAt"),
        "reasoning": snap.get("reasoning"),
    }
