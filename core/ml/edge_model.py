"""
Forward-looking ML edge model: P(price is higher after H days by more than round-trip costs).

Unlike `ml.scenario_model` (which describes the *current* regime), this model is trained on future
outcomes net of costs. Works on closed daily candles so one 300-bar exchange request is enough.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

EDGE_FEATURES = [
    "ret_5",
    "ret_20",
    "ret_60",
    "ret_120",
    "ma_gap_20",
    "ma_gap_50",
    "ma_gap_150",
    "range_pos_55",
    "drawdown_90",
    "vol_ratio",
    "vol_level",
    "btc_ret_20",
    "btc_ret_60",
    "btc_ma_gap_100",
]
MIN_BARS = 160


def _scaled_return(close: pd.Series, vol: pd.Series, n: int) -> pd.Series:
    return (np.log(close / close.shift(n)) / (vol * np.sqrt(n))).clip(-4, 4)


def build_edge_features(daily: pd.DataFrame, btc_daily: pd.DataFrame) -> pd.DataFrame:
    """Causal features per closed daily bar. Both frames: DatetimeIndex, columns high/low/close."""
    c = daily["close"].astype(float)
    r = np.log(c / c.shift(1))
    vol = r.rolling(30).std().clip(lower=1e-4)
    out = pd.DataFrame(index=daily.index)
    for n in (5, 20, 60, 120):
        out[f"ret_{n}"] = _scaled_return(c, vol, n)
    for n in (20, 50, 150):
        ma = c.rolling(n).mean()
        out[f"ma_gap_{n}"] = (np.log(c / ma) / (vol * np.sqrt(n))).clip(-4, 4)
    hi = daily["high"].astype(float).rolling(55).max()
    lo = daily["low"].astype(float).rolling(55).min()
    out["range_pos_55"] = (c - lo) / (hi - lo).clip(lower=1e-12)
    out["drawdown_90"] = c / c.rolling(90).max() - 1.0
    out["vol_ratio"] = np.log(r.rolling(10).std().clip(lower=1e-4) / vol)
    out["vol_level"] = np.log(vol)
    b = btc_daily["close"].astype(float)
    bvol = np.log(b / b.shift(1)).rolling(30).std().clip(lower=1e-4)
    ctx = pd.DataFrame(
        {
            "btc_ret_20": _scaled_return(b, bvol, 20),
            "btc_ret_60": _scaled_return(b, bvol, 60),
            "btc_ma_gap_100": (np.log(b / b.rolling(100).mean()) / (bvol * 10.0)).clip(-4, 4),
        }
    )
    return out.join(ctx.reindex(out.index, method="ffill", limit=1))[EDGE_FEATURES]


def edge_labels(daily: pd.DataFrame, horizon: int, round_trip_cost: float) -> pd.Series:
    """1 when buying the close and selling `horizon` days later beats costs; NaN when unknown."""
    c = daily["close"].astype(float)
    fwd = c.shift(-int(horizon)) / c - 1.0
    return (fwd > float(round_trip_cost)).astype(float).where(fwd.notna())


def fit_edge_model(x: pd.DataFrame, y: pd.Series, kind: str = "blend") -> dict[str, Any]:
    """kind: logit | trees | blend (mean of both)."""
    models: list[Any] = []
    if kind in ("logit", "blend"):
        models.append(make_pipeline(StandardScaler(), LogisticRegression(C=0.02, max_iter=1000)))
    if kind in ("trees", "blend"):
        models.append(
            HistGradientBoostingClassifier(
                max_iter=80,
                learning_rate=0.04,
                max_depth=3,
                min_samples_leaf=200,
                l2_regularization=10.0,
                early_stopping=False,
                random_state=7,
            )
        )
    for m in models:
        m.fit(x[EDGE_FEATURES].to_numpy(float), y.to_numpy(int))
    return {"models": models, "kind": kind, "features": list(EDGE_FEATURES)}


def predict_edge(model: dict[str, Any], x: pd.DataFrame) -> np.ndarray:
    a = x[model["features"]].to_numpy(float)
    return np.mean([m.predict_proba(a)[:, 1] for m in model["models"]], axis=0)
