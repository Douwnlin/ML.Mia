from __future__ import annotations

from chart_data import fetch_coinbase_candles
from market_state import MarketStateEngine


def build_demo_candles(count: int = 40) -> list[dict[str, float]]:
    candles: list[dict[str, float]] = []
    price = 100.0
    for idx in range(count):
        open_price = price
        close = price + (0.5 if idx % 2 == 0 else -0.3)
        high = max(open_price, close) + 0.2
        low = min(open_price, close) - 0.2
        volume = 1000.0 + idx * 5
        candles.append(
            {
                "open": open_price,
                "high": high,
                "low": low,
                "close": close,
                "volume": volume,
            }
        )
        price = close
    return candles


if __name__ == "__main__":
    engine = MarketStateEngine()
    candles = fetch_coinbase_candles("BTC-USD", 3600)
    features = engine.compute(candles)
    for key in sorted(features):
        print(f"{key}: {features[key]:.6f}")
