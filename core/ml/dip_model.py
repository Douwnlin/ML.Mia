"""
ML win probability for "buy the dip in an uptrend" trades.

Label: bought next open, sold by `dip_exit`, did it win after costs? Skill is uneven — clear in
2020–2024, close to none in 2025–2026 — so one dip trade at a time is the default limit.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from core.ml.edge_model import EDGE_FEATURES, build_edge_features

DIP_FEATURES = [*EDGE_FEATURES, "rsi_2", "rsi_3", "rsi_5", "gap_5", "btc_rsi_2"]
DIP_RSI_MAX = 35.0
DIP_MAX_DAYS = 10


def rsi(close: pd.Series, n: int) -> pd.Series:
    d = close.diff()
    up = d.clip(lower=0.0).ewm(alpha=1.0 / n, adjust=False).mean()
    dn = (-d.clip(upper=0.0)).ewm(alpha=1.0 / n, adjust=False).mean()
    return 100.0 - 100.0 / (1.0 + up / dn.replace(0.0, 1e-12))


def build_dip_features(
    daily: pd.DataFrame, btc_daily: pd.DataFrame, annual_vol: Any, edge: pd.DataFrame | None = None
) -> pd.DataFrame:
    """
    `annual_vol`: ML forecast (series or number); only scales the distance from the 5-day average.
    `edge`: ready-made `build_edge_features` output, to avoid computing it twice.
    """
    c = daily["close"].astype(float)
    out = build_edge_features(daily, btc_daily) if edge is None else edge.copy()
    for n in (2, 3, 5):
        out[f"rsi_{n}"] = rsi(c, n)
    out["gap_5"] = (np.log(c / c.rolling(5).mean()) / annual_vol).clip(-1.0, 1.0)
    out["btc_rsi_2"] = rsi(btc_daily["close"].astype(float), 2).reindex(out.index, method="ffill", limit=1)
    return out[DIP_FEATURES]


def dip_setup(close: pd.Series, trend_on: pd.Series) -> pd.Series:
    """Sharp pullback while the larger uptrend is intact."""
    c = close.astype(float)
    up = (c > c.rolling(100).mean()) & ((trend_on > 0.5) | (c > c.rolling(50).mean()))
    return up & (rsi(c, 2) < DIP_RSI_MAX)


def dip_exit(close: float, ma10: float, ma100: float, days_held: int) -> str | None:
    if close > ma10:
        return "Bounce reached the 10-day average"
    if days_held >= DIP_MAX_DAYS:
        return f"No bounce after {DIP_MAX_DAYS} days"
    if close < 0.97 * ma100:
        return "Uptrend broken"
    return None


def fit_dip_model(x: pd.DataFrame, y: pd.Series) -> dict[str, Any]:
    models = [
        make_pipeline(StandardScaler(), LogisticRegression(C=0.02, max_iter=1000)),
        HistGradientBoostingClassifier(
            max_iter=60,
            learning_rate=0.05,
            max_depth=2,
            min_samples_leaf=60,
            l2_regularization=10.0,
            random_state=7,
        ),
    ]
    a, t = x[DIP_FEATURES].to_numpy(float), y.to_numpy(int)
    for m in models:
        m.fit(a, t)
    return {"models": models, "features": list(DIP_FEATURES)}


def predict_dip(model: dict[str, Any], x: pd.DataFrame) -> np.ndarray:
    a = x[model["features"]].to_numpy(float)
    return np.mean([m.predict_proba(a)[:, 1] for m in model["models"]], axis=0)
