import numpy as np


class VolatilityEngine:
    def __init__(self):
        self.volatility: dict[str, float] = {}

    def update(self, symbol: str, prices) -> None:
        if prices is None:
            return
        arr = np.asarray(prices, dtype=float)
        arr = arr[np.isfinite(arr)]
        if arr.size < 3:
            return
        returns = np.diff(np.log(np.clip(arr, 1e-12, None)))
        if returns.size == 0:
            return
        vol = float(np.std(returns))
        if np.isfinite(vol):
            self.volatility[str(symbol)] = vol

    def get_adjustment(self, symbol: str) -> float:
        vol = float(self.volatility.get(str(symbol), 0.01))
        adj = 1.0 / (vol + 1e-6)
        return float(min(max(adj, 0.5), 2.0))

    def get_level(self, symbol: str) -> str:
        vol = float(self.volatility.get(str(symbol), 0.01))
        if vol >= 0.03:
            return "HIGH"
        if vol >= 0.015:
            return "MEDIUM"
        return "LOW"
