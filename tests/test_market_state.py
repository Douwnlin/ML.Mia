from __future__ import annotations

import os
import sys
import unittest

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from market_state import MarketStateEngine


def build_candles(count: int) -> list[dict[str, float]]:
    candles: list[dict[str, float]] = []
    price = 100.0
    for idx in range(count):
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
                "volume": 1000.0 + idx,
            }
        )
        price = close
    return candles


class MarketStateEngineTests(unittest.TestCase):
    def test_requires_min_candles(self) -> None:
        engine = MarketStateEngine()
        with self.assertRaises(ValueError):
            engine.compute(build_candles(engine.required_candles() - 1))

    def test_outputs_flat_numeric_features(self) -> None:
        engine = MarketStateEngine()
        features = engine.compute(build_candles(engine.required_candles() + 5))
        self.assertIsInstance(features, dict)
        self.assertGreater(len(features), 0)
        for key, value in features.items():
            self.assertIsInstance(key, str)
            self.assertIsInstance(value, (int, float, bool))

    def test_deterministic(self) -> None:
        engine = MarketStateEngine()
        candles = build_candles(engine.required_candles() + 5)
        first = engine.compute(candles)
        second = engine.compute(candles)
        self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()
