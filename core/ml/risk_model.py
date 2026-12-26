"""
ML volatility forecast: how violently a coin is likely to move over the next H days.

Direction is close to a coin flip at this horizon; the size of moves is not. The forecast sets
position size, so every trade carries a similar amount of risk.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

VOL_FEATURES = ["rv_5", "rv_10", "rv_30", "rv_90", "park_10", "park_30", "abs_ret_5", "down_30", "btc_rv_10", "btc_rv_30"]
VOL_HORIZON = 10
MIN_BARS = 95
_FLOOR = 1e-4


def _rv(r: pd.Series, n: int) -> pd.Series:
    return np.log(np.sqrt((r**2).rolling(n).mean()).clip(lower=_FLOOR))


def build_vol_features(daily: pd.DataFrame, btc_daily: pd.DataFrame) -> pd.DataFrame:
    """Causal log-volatility features per closed daily bar (DatetimeIndex, columns high/low/close)."""
    c = daily["close"].astype(float)
    r = np.log(c / c.shift(1))
    rng2 = np.log(daily["high"].astype(float) / daily["low"].astype(float)) ** 2 / (4.0 * np.log(2.0))
    b = btc_daily["close"].astype(float)
    br = np.log(b / b.shift(1))
    out = pd.DataFrame(index=daily.index)
    for n in (5, 10, 30, 90):
        out[f"rv_{n}"] = _rv(r, n)
    for n in (10, 30):
        # Feeds with one price a day have no daily range: use the close-to-close figure instead.
        park = np.log(np.sqrt(rng2.rolling(n).mean()).clip(lower=_FLOOR))
        out[f"park_{n}"] = park.where(rng2.rolling(n).max() > 0, out[f"rv_{n}"])
    out["abs_ret_5"] = np.log(r.abs().rolling(5).max().clip(lower=_FLOOR))
    out["down_30"] = _rv(r.clip(upper=0.0), 30)
    btc = pd.DataFrame({"btc_rv_10": _rv(br, 10), "btc_rv_30": _rv(br, 30)})
    return out.join(btc.reindex(out.index, method="ffill", limit=1))[VOL_FEATURES]


def vol_labels(daily: pd.DataFrame, horizon: int = VOL_HORIZON) -> pd.Series:
    """Log realised daily volatility over the *next* `horizon` days; NaN when unknown."""
    c = daily["close"].astype(float)
    return _rv(np.log(c / c.shift(1)), horizon).shift(-int(horizon))


def fit_vol_model(x: pd.DataFrame, y: pd.Series) -> dict[str, Any]:
    a, t = x[VOL_FEATURES].to_numpy(float), y.to_numpy(float)
    models = [
        make_pipeline(StandardScaler(), Ridge(alpha=50.0)),
        HistGradientBoostingRegressor(
            max_iter=100,
            learning_rate=0.05,
            max_depth=3,
            min_samples_leaf=150,
            l2_regularization=10.0,
            early_stopping=False,
            random_state=7,
        ),
    ]
    for m in models:
        m.fit(a, t)
    return {"models": models, "features": list(VOL_FEATURES), "horizon": VOL_HORIZON}


def predict_annual_vol(model: dict[str, Any], x: pd.DataFrame) -> np.ndarray:
    """Annualised volatility forecast (0.60 = 60% a year)."""
    a = x[model["features"]].to_numpy(float)
    return np.exp(np.mean([m.predict(a) for m in model["models"]], axis=0)) * np.sqrt(365.0)
