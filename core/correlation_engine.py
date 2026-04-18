import numpy as np


class CorrelationEngine:
    def __init__(self):
        self.matrix: dict[tuple[str, str], float] = {}
        self.symbols: list[str] = []

    def update(self, price_data: dict[str, np.ndarray]) -> None:
        symbols = list(price_data.keys())
        self.symbols = symbols
        returns: dict[str, np.ndarray] = {}
        for symbol in symbols:
            arr = np.asarray(price_data[symbol], dtype=float)
            arr = arr[np.isfinite(arr)]
            if arr.size < 3:
                continue
            r = np.diff(np.log(np.clip(arr, 1e-12, None)))
            if r.size > 1:
                returns[symbol] = r
        for s1 in returns:
            for s2 in returns:
                if s1 == s2:
                    continue
                m = min(len(returns[s1]), len(returns[s2]))
                if m < 2:
                    continue
                a = returns[s1][-m:]
                b = returns[s2][-m:]
                corr = float(np.corrcoef(a, b)[0, 1])
                if np.isfinite(corr):
                    self.matrix[(s1, s2)] = corr

    def get_correlation(self, s1: str, s2: str) -> float:
        if s1 == s2:
            return 1.0
        return float(self.matrix.get((s1, s2), 0.0))

    def is_correlated(self, symbol: str, open_positions: dict, threshold: float = 0.8) -> tuple[bool, str | None, float]:
        for other_symbol in open_positions.keys():
            if other_symbol == symbol:
                continue
            corr = self.get_correlation(symbol, other_symbol)
            if corr > threshold:
                return True, str(other_symbol), float(corr)
        return False, None, 0.0

    def snapshot(self, symbols: list[str]) -> dict:
        values: dict[str, dict[str, float]] = {}
        for s1 in symbols:
            row: dict[str, float] = {}
            for s2 in symbols:
                row[s2] = self.get_correlation(s1, s2)
            values[s1] = row
        return {"symbols": symbols, "values": values}
