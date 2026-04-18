"""
Registered trading strategies: metadata + execute(features, df) → action / confidence.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Literal

StrategyType = Literal["TREND", "RANGE", "UNIVERSAL"]
TradeAction = Literal["BUY", "SELL", "WAIT"]

ExecuteFn = Callable[[dict[str, float], Any], dict[str, Any]]


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(x)))


def _exec_momentum(features: dict[str, float], df: Any) -> dict[str, Any]:
    latest = df.iloc[-1]
    ts = float(latest.get("trend_strength", 0.0) or 0.0)
    m = float(features.get("momentum", 0.0) or 0.0)
    blend = 0.65 * ts + 0.35 * m
    if blend > 0.012:
        return {"action": "BUY", "confidence": _clamp(abs(blend) * 18.0, 0.0, 0.95)}
    if blend < -0.012:
        return {"action": "SELL", "confidence": _clamp(abs(blend) * 18.0, 0.0, 0.95)}
    return {"action": "WAIT", "confidence": _clamp(abs(blend) * 10.0, 0.0, 0.45)}


def _exec_mean_reversion(features: dict[str, float], df: Any) -> dict[str, Any]:
    prices = df["close"].astype(float)
    w = min(20, max(5, len(prices) - 1))
    mean = prices.rolling(w).mean()
    std = prices.rolling(w).std().replace(0, 1e-12)
    z = float((prices.iloc[-1] - mean.iloc[-1]) / std.iloc[-1])
    zf = float(features.get("z_score", 0.0) or 0.0) * 2.0
    zcomb = 0.6 * z + 0.4 * zf
    if zcomb < -1.35:
        return {"action": "BUY", "confidence": _clamp(abs(zcomb) / 3.5, 0.0, 0.92)}
    if zcomb > 1.35:
        return {"action": "SELL", "confidence": _clamp(abs(zcomb) / 3.5, 0.0, 0.92)}
    return {"action": "WAIT", "confidence": _clamp(abs(zcomb) / 4.0, 0.0, 0.4)}


def _exec_breakout(features: dict[str, float], df: Any) -> dict[str, Any]:
    close = df["close"].astype(float)
    if len(close) < 25:
        return {"action": "WAIT", "confidence": 0.0}
    window = close.iloc[-21:-1]
    hi = float(window.max())
    lo = float(window.min())
    c = float(close.iloc[-1])
    vol = abs(float(features.get("volatility", 0.0) or 0.0))
    eps = 0.0008 + 0.01 * vol
    if c > hi * (1.0 + eps):
        return {"action": "BUY", "confidence": _clamp(0.42 + vol * 8.0, 0.0, 0.88)}
    if c < lo * (1.0 - eps):
        return {"action": "SELL", "confidence": _clamp(0.42 + vol * 8.0, 0.0, 0.88)}
    return {"action": "WAIT", "confidence": 0.15}


def _exec_volatility(features: dict[str, float], df: Any) -> dict[str, Any]:
    """HIGH_VOL-aware: fade stretched moves, stay flat when vol undefined."""
    v = abs(float(features.get("volatility", 0.0) or 0.0))
    latest = df.iloc[-1]
    ts = float(latest.get("trend_strength", 0.0) or 0.0)
    if v < 0.008:
        return {"action": "WAIT", "confidence": 0.12}
    # elevated vol: light counter-trend if stretched
    if ts > 0.02:
        return {"action": "SELL", "confidence": _clamp(0.28 + v * 6.0, 0.0, 0.65)}
    if ts < -0.02:
        return {"action": "BUY", "confidence": _clamp(0.28 + v * 6.0, 0.0, 0.65)}
    return {"action": "WAIT", "confidence": _clamp(0.2 + v * 4.0, 0.0, 0.5)}


@dataclass
class StrategySpec:
    name: str
    type: StrategyType
    expected_regime: list[str]
    execute: ExecuteFn
    ensemble_tag: str
    feature_keys: tuple[str, ...] = ("momentum", "trend", "rsi", "volatility")
    enabled: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "type": self.type,
            "expected_regime": list(self.expected_regime),
            "ensemble_tag": self.ensemble_tag,
            "enabled": self.enabled,
        }


DEFAULT_STRATEGIES: list[StrategySpec] = [
    StrategySpec(
        name="momentum",
        type="TREND",
        expected_regime=["TREND"],
        execute=_exec_momentum,
        ensemble_tag="MOMENTUM",
        feature_keys=("momentum", "trend", "volume"),
    ),
    StrategySpec(
        name="mean_reversion",
        type="RANGE",
        expected_regime=["RANGE"],
        execute=_exec_mean_reversion,
        ensemble_tag="MEAN_REVERSION",
        feature_keys=("z_score", "rsi", "trend"),
    ),
    StrategySpec(
        name="breakout",
        type="TREND",
        expected_regime=["TREND"],
        execute=_exec_breakout,
        ensemble_tag="BREAKOUT",
        feature_keys=("volatility", "volume", "momentum"),
    ),
    StrategySpec(
        name="volatility",
        type="UNIVERSAL",
        expected_regime=["HIGH_VOL"],
        execute=_exec_volatility,
        ensemble_tag="VOLATILITY",
        feature_keys=("volatility", "trend"),
    ),
]

_REGISTRY_BY_NAME: dict[str, StrategySpec] = {s.name: s for s in DEFAULT_STRATEGIES}


def all_strategies() -> list[StrategySpec]:
    return list(DEFAULT_STRATEGIES)


def get_strategy(name: str) -> StrategySpec | None:
    return _REGISTRY_BY_NAME.get(str(name).lower())


def legacy_allocation_key(registry_name: str | None, ensemble_tag: str | None = None) -> str:
    """Maps dynamic registry / ensemble tag to TREND | MR for gates and allocations."""
    raw = str(ensemble_tag or registry_name or "TREND").upper()
    if "MEAN" in raw or raw in ("MR", "MEAN_REVERSION"):
        return "MR"
    return "TREND"


def is_disabled(name: str, runtime_config: dict | None) -> bool:
    rc = runtime_config or {}
    raw = rc.get("disabled_strategies") or []
    if not isinstance(raw, list):
        return False
    blocked = {str(x).lower() for x in raw}
    return str(name).lower() in blocked
