from __future__ import annotations

import math
import os
import sys

import pytest

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from market_state import MarketStateEngine


def build_candles(count: int) -> list[dict[str, float]]:
    candles: list[dict[str, float]] = []
    price = 100.0
    for _ in range(count):
        open_price = price
        close = price + 1.0
        high = close + 0.5
        low = open_price - 0.5
        candles.append(
            {
                "open": open_price,
                "high": high,
                "low": low,
                "close": close,
                "volume": 1000.0,
            }
        )
        price = close
    return candles


def test_requires_minimum_candles() -> None:
    engine = MarketStateEngine()
    candles = build_candles(engine.required_candles() - 1)
    with pytest.raises(ValueError, match="Not enough candles"):
        engine.compute(candles)


def test_rejects_non_sequence_input() -> None:
    engine = MarketStateEngine()
    with pytest.raises(ValueError, match="Candles must be a sequence"):
        engine.compute(123)  # type: ignore[arg-type]


def test_rejects_missing_fields() -> None:
    engine = MarketStateEngine()
    candles = build_candles(engine.required_candles())
    del candles[0]["volume"]
    with pytest.raises(ValueError, match="Missing 'volume'"):
        engine.compute(candles)


def test_rejects_non_numeric_values() -> None:
    engine = MarketStateEngine()
    candles = build_candles(engine.required_candles())
    candles[0]["close"] = "bad"  # type: ignore[assignment]
    with pytest.raises(ValueError, match="Non-numeric 'close'"):
        engine.compute(candles)


def test_rejects_non_finite_values() -> None:
    engine = MarketStateEngine()
    candles = build_candles(engine.required_candles())
    candles[0]["high"] = math.inf
    with pytest.raises(ValueError, match="Non-finite 'high'"):
        engine.compute(candles)


def test_rejects_bool_values() -> None:
    engine = MarketStateEngine()
    candles = build_candles(engine.required_candles())
    candles[0]["open"] = True  # type: ignore[assignment]
    with pytest.raises(ValueError, match="Non-numeric 'open'"):
        engine.compute(candles)


def test_returns_flat_numeric_features() -> None:
    engine = MarketStateEngine()
    candles = build_candles(engine.required_candles() + 5)
    features = engine.compute(candles)
    assert isinstance(features, dict)
    assert features
    for key, value in features.items():
        assert isinstance(key, str)
        assert isinstance(value, (int, float, bool))
