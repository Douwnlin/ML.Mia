"""
Multi-timeframe feature extraction from OHLCV (pandas) — reusable for scoring / UI.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd


def _std_closes(closes: np.ndarray) -> float:
    if closes.size < 2:
        return 0.0
    return float(np.std(closes, ddof=0))


def _rsi_14(closes: pd.Series) -> float:
    c = closes.astype(float)
    if len(c) < 15:
        return 50.0
    delta = c.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)
    avg_gain = gain.rolling(14, min_periods=2).mean()
    avg_loss = loss.rolling(14, min_periods=2).mean()
    rs = avg_gain / avg_loss.replace(0, 1e-12)
    out = 100.0 - (100.0 / (1.0 + rs))
    v = float(out.iloc[-1])
    if not np.isfinite(v):
        return 50.0
    return max(0.0, min(100.0, v))


@dataclass
class MarketFeatures:
    momentum: float
    trend_strength: float
    volatility: float
    rsi: float
    volume_spike: float

    def to_dict(self) -> dict[str, float]:
        return {
            "momentum": self.momentum,
            "trend_strength": self.trend_strength,
            "volatility": self.volatility,
            "rsi": self.rsi,
            "volume_spike": self.volume_spike,
        }


def extract_features_from_ohlcv(df: pd.DataFrame | None) -> MarketFeatures:
    """Feature row from a single timeframe OHLCV dataframe."""
    if df is None or len(df) < 25:
        return MarketFeatures(0.0, 0.0, 0.0, 50.0, 1.0)
    close = df["close"].astype(float)
    vol = df["volume"].astype(float)
    c0 = float(close.iloc[-1])
    c10 = float(close.iloc[-10]) if len(close) >= 10 else float(close.iloc[0])
    c_start = float(close.iloc[0])
    momentum = (c0 - c10) / c10 if abs(c10) > 1e-12 else 0.0
    trend_strength = (c0 - c_start) / c_start if abs(c_start) > 1e-12 else 0.0
    tail = close.tail(20).to_numpy()
    volatility = _std_closes(tail)
    rsi = _rsi_14(close)
    vm = float(vol.tail(20).mean() or 1e-12)
    v0 = float(vol.iloc[-1])
    volume_spike = v0 / vm if vm > 1e-12 else 1.0
    return MarketFeatures(
        momentum=float(momentum),
        trend_strength=float(trend_strength),
        volatility=float(volatility),
        rsi=float(rsi),
        volume_spike=float(volume_spike),
    )


@dataclass
class MultiTFFeatures:
    tf1m: MarketFeatures
    tf5m: MarketFeatures
    tf15m: MarketFeatures

    def to_dict(self) -> dict[str, Any]:
        return {
            "tf1m": self.tf1m.to_dict(),
            "tf5m": self.tf5m.to_dict(),
            "tf15m": self.tf15m.to_dict(),
        }


def build_multi_tf(raw: dict[str, pd.DataFrame]) -> MultiTFFeatures:
    """Build multi-TF feature bundle from fetch_multi_tf output."""
    return MultiTFFeatures(
        tf1m=extract_features_from_ohlcv(raw.get("1m")),
        tf5m=extract_features_from_ohlcv(raw.get("5m")),
        tf15m=extract_features_from_ohlcv(raw.get("15m")),
    )
