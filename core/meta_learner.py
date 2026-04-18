"""
Adaptive feature weights + confidence calibration from recent trade outcomes.
Weights persist in sim_state.runtime_config["meta_weights"].
"""

from __future__ import annotations

import json
import math
from typing import Any

FEATURE_KEYS = ("momentum", "trend", "volume", "rsi", "volatility")


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(x)))


def _rsi_series(close, period: int = 14):
    try:
        import pandas as pd

        s = close if hasattr(close, "diff") else pd.Series(close)
        delta = s.diff()
        gain = delta.clip(lower=0.0)
        loss = (-delta).clip(lower=0.0)
        avg_gain = gain.rolling(period, min_periods=2).mean()
        avg_loss = loss.rolling(period, min_periods=2).mean()
        rs = avg_gain / avg_loss.replace(0, 1e-12)
        out = 100.0 - (100.0 / (1.0 + rs))
        return out
    except Exception:
        return None


def extract_features(df) -> dict[str, float]:
    """Normalized features from the latest row (+ history for RSI / momentum)."""
    if df is None or len(df) < 25:
        return {k: 0.0 for k in FEATURE_KEYS}
    latest = df.iloc[-1]
    close = df["close"].astype(float)
    vol_s = df["volume"].astype(float)

    momentum = 0.0
    if len(close) > 6:
        c0 = float(close.iloc[-1])
        c5 = float(close.iloc[-6])
        if c5 > 0:
            momentum = _clamp((c0 / c5 - 1.0) * 25.0, -1.0, 1.0)

    trend = _clamp(float(latest.get("trend_strength", 0.0) or 0.0) * 15.0, -1.0, 1.0)

    vol_mean = float(vol_s.tail(20).mean() or 1e-12)
    v0 = float(latest.get("volume", 0.0) or 0.0)
    volume = _clamp((v0 / vol_mean - 1.0), -1.0, 1.0)

    rsi_raw = _rsi_series(close)
    rsi_val = float(rsi_raw.iloc[-1]) if rsi_raw is not None and len(rsi_raw) else 50.0
    rsi = _clamp((rsi_val - 50.0) / 50.0, -1.0, 1.0)

    volat = _clamp(float(latest.get("volatility", 0.0) or 0.0) * 80.0, -1.0, 1.0)

    z_score = 0.0
    if len(close) > 30:
        try:
            from quant.feature_engine import returns_from_closes, z_score_last

            xs = [float(x) for x in close.tail(120).tolist() if x is not None]
            rets = returns_from_closes(xs, log_returns=True)
            if len(rets) > 5:
                z_raw = z_score_last(rets, window=min(19, len(rets) - 1))
                z_score = _clamp(float(z_raw) / 3.0, -1.0, 1.0)
        except Exception:
            z_score = 0.0

    return {
        "momentum": momentum,
        "trend": trend,
        "volume": volume,
        "rsi": rsi,
        "volatility": volat,
        "z_score": z_score,
    }


def default_meta_weights() -> dict[str, float]:
    return {
        "momentum": 0.22,
        "trend": 0.22,
        "volume": 0.18,
        "rsi": 0.18,
        "volatility": -0.20,
    }


def _normalize_weights(w: dict[str, float]) -> dict[str, float]:
    s = sum(abs(float(w.get(k, 0.0))) for k in FEATURE_KEYS)
    if s <= 1e-12:
        return default_meta_weights()
    return {k: float(w.get(k, 0.0)) / s for k in FEATURE_KEYS}


def feature_score(features: dict[str, float], weights: dict[str, float]) -> float:
    w = _normalize_weights(weights)
    raw = sum(w.get(k, 0.0) * float(features.get(k, 0.0)) for k in FEATURE_KEYS)
    return _clamp(raw, -1.0, 1.0)


def win_rate_last_n(trades: list[dict], n: int = 20) -> float:
    if not trades:
        return 0.5
    recent = trades[-n:] if len(trades) > n else trades
    wins = sum(1 for t in recent if float(t.get("pnl", 0.0) or 0.0) > 0.0)
    return wins / max(1, len(recent))


def apply_meta_to_ensemble(
    ensemble: dict[str, Any],
    features: dict[str, float],
    weights: dict[str, float],
    win_rate: float,
) -> dict[str, Any]:
    """Blend ensemble confidence / signal using meta score and recent win rate."""
    out = dict(ensemble)
    score = feature_score(features, weights)
    perf_mult = _clamp(0.5 + float(win_rate), 0.45, 1.55)
    conf = float(out.get("confidence", 0.0) or 0.0)
    conf = _clamp(conf * perf_mult * (1.0 + 0.12 * score), 0.0, 1.0)
    out["confidence"] = conf
    out["meta_score"] = score
    out["meta_win_rate"] = float(win_rate)
    fs = float(out.get("final_signal", 0.0) or 0.0)
    fs = _clamp(fs * (1.0 + 0.12 * score), -1.0, 1.0)
    out["final_signal"] = fs
    th = out.get("thresholds") or {}
    bt = float(th.get("buy_threshold", 0.18))
    st = float(th.get("sell_threshold", -0.14))
    if fs > bt:
        out["action"] = "BUY"
    elif fs < st:
        out["action"] = "SELL"
    else:
        out["action"] = "WAIT"
    return out


def update_weights_from_trades(
    weights: dict[str, float],
    trades: list[dict],
    *,
    window: int = 50,
    learning_rate: float = 0.012,
) -> dict[str, float]:
    """Online update from last `window` trades that include features_json."""
    w = {k: float(weights.get(k, default_meta_weights()[k])) for k in FEATURE_KEYS}
    recent = trades[-window:] if len(trades) > window else trades
    for t in recent:
        reward = 1.0 if float(t.get("pnl", 0.0) or 0.0) > 0.0 else -1.0
        raw = t.get("features_json")
        if not raw:
            continue
        try:
            fobj = json.loads(raw) if isinstance(raw, str) else raw
        except (json.JSONDecodeError, TypeError):
            continue
        if not isinstance(fobj, dict):
            continue
        for k in FEATURE_KEYS:
            fk = float(fobj.get(k, 0.0))
            w[k] = w[k] + learning_rate * reward * fk
    return _normalize_weights(w)


def merge_meta_into_runtime(runtime_config: dict, trades: list[dict]) -> dict:
    """Return updated runtime_config with meta_weights after learning."""
    rc = dict(runtime_config or {})
    prev = rc.get("meta_weights")
    if not isinstance(prev, dict):
        prev = default_meta_weights()
    new_w = update_weights_from_trades(prev, trades)
    rc["meta_weights"] = new_w
    return rc
