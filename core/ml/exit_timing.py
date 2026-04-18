"""
ML-driven exit timing (advisory + optional exits). Does not replace stop-loss / trailing;
those are evaluated first in the sim loop.

Lightweight logistic head + optional SGD online updates stored in `runtime_config["ml_exit_model"]`.
"""

from __future__ import annotations

import math
import time
from typing import Any, Literal, TypedDict

import pandas as pd

from core.multi_tf_features import extract_features_from_ohlcv

EXIT_FEATURE_DIM = 9


class ExitPrediction(TypedDict):
    action: Literal["HOLD", "EXIT", "PARTIAL_EXIT"]
    confidence: float
    score: float


def _sigmoid(z: float) -> float:
    z = max(-30.0, min(30.0, z))
    return 1.0 / (1.0 + math.exp(-z))


def _clamp(x: float, lo: float = -1.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


def _alignment(strategy_side: str | None, position_side: str) -> float:
    ps = str(position_side).lower()
    ss = str(strategy_side or "").lower()
    if ss not in ("long", "short"):
        return 0.0
    return 1.0 if ss == ps else -1.0


def build_exit_feature_vector(
    pos: dict[str, Any],
    df: pd.DataFrame | None,
    mark_price: float,
    *,
    strategy_side: str | None,
    position_side: str,
) -> list[float]:
    """
    Per-position feature row aligned with EXIT_FEATURE_DIM / ml_exit_model weights.

    Order: unrealized return, short/medium momentum, trend, volatility, RSI offset,
    volume spike, normalized holding time, signal alignment.
    """
    mp = float(mark_price)
    entry = float(pos.get("entry", 0.0) or 0.0)
    if entry <= 0:
        return [0.0] * EXIT_FEATURE_DIM

    ps = str(position_side).lower()
    if ps == "long":
        ur = (mp - entry) / entry
    else:
        ur = (entry - mp) / entry
    ur = _clamp(ur, -1.0, 1.0)

    mom1 = 0.0
    mom5 = 0.0
    trend = 0.0
    vol = 0.0
    rsi_n = 0.0
    vspike = 0.0
    if df is not None and len(df) >= 3:
        close = df["close"].astype(float)
        c0 = float(close.iloc[-1])
        c1 = float(close.iloc[-2])
        if abs(c1) > 1e-12:
            mom1 = (c0 - c1) / c1
        if len(close) >= 6:
            c5 = float(close.iloc[-6])
            if abs(c5) > 1e-12:
                mom5 = (c0 - c5) / c5
        mf = extract_features_from_ohlcv(df)
        trend = _clamp(float(mf.trend_strength) * 5.0)
        vol = _clamp(float(mf.volatility) * 20.0)
        rsi_n = _clamp((float(mf.rsi) / 100.0) - 0.5, -0.5, 0.5)
        vspike = _clamp(float(mf.volume_spike) - 1.0)

    opened = float(pos.get("opened_at_unix") or time.time())
    hold_h = min(max(0.0, (time.time() - opened) / 3600.0), 168.0) / 168.0
    align = _alignment(strategy_side, position_side)

    return [
        ur,
        _clamp(mom1 * 10.0),
        _clamp(mom5 * 10.0),
        trend,
        vol,
        rsi_n,
        vspike,
        hold_h,
        align,
    ]


def get_or_init_ml_exit_model(rc: dict[str, Any]) -> tuple[list[float], float]:
    raw = rc.get("ml_exit_model")
    if isinstance(raw, dict):
        w = raw.get("w")
        b = raw.get("b")
        if isinstance(w, list) and len(w) == EXIT_FEATURE_DIM:
            ww = [float(x) for x in w]
            bb = float(b) if b is not None else -1.2
            return ww, bb
    # Cold start: negative bias → sigmoid < 0.3 → HOLD until data adapts weights.
    return [0.0] * EXIT_FEATURE_DIM, -1.2


def predict_exit_from_features(
    feats: list[float],
    rc: dict[str, Any],
    *,
    high: float,
    low: float,
) -> ExitPrediction:
    """Map logistic score to HOLD / EXIT / PARTIAL_EXIT bands (user-specified thresholds)."""
    if len(feats) != EXIT_FEATURE_DIM:
        return ExitPrediction(action="HOLD", confidence=0.5, score=0.5)
    w, b = get_or_init_ml_exit_model(rc)
    z = sum(wi * fi for wi, fi in zip(w, feats)) + b
    score = _sigmoid(z)
    hi = float(high)
    lo = float(low)
    if score > hi:
        return ExitPrediction(action="EXIT", confidence=score, score=score)
    if score < lo:
        return ExitPrediction(action="HOLD", confidence=1.0 - score, score=score)
    mid_conf = max(score, 1.0 - score)
    return ExitPrediction(action="PARTIAL_EXIT", confidence=mid_conf, score=score)


def apply_ml_exit_online_update(
    rc: dict[str, Any],
    feats: list[float],
    label: float,
    *,
    lr: float,
) -> dict[str, Any]:
    """
    One SGD step on cross-entropy for a single example.
    `label` is in [0, 1] — use binary (pnl>0) or soft target from reward shaping
    (`logistic_label_from_reward`).
    """
    if len(feats) != EXIT_FEATURE_DIM:
        return dict(rc)
    w, b = get_or_init_ml_exit_model(rc)
    z = sum(wi * fi for wi, fi in zip(w, feats)) + b
    pred = _sigmoid(z)
    err = pred - float(label)
    step = float(lr) * err
    w_new = [float(wi) - step * fi for wi, fi in zip(w, feats)]
    b_new = float(b) - step
    w_new = [max(-3.0, min(3.0, x)) for x in w_new]
    b_new = max(-3.0, min(3.0, b_new))
    out = dict(rc)
    out["ml_exit_model"] = {"w": w_new, "b": b_new}
    return out
