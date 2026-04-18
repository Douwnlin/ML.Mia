from collections import defaultdict


def _clamp(value: float, lower: float, upper: float) -> float:
    return max(lower, min(upper, value))


class StrategyAutoAdjuster:
    def __init__(self) -> None:
        self.weights: dict[tuple[str, str, str], float] = {}

    def update_from_trades(self, trades: list[dict]) -> None:
        buckets: dict[tuple[str, str, str], list[float]] = defaultdict(list)
        for trade in trades:
            symbol = str(trade.get("symbol") or "UNKNOWN")
            scenario = str(trade.get("scenario") or "UNKNOWN")
            strategy = str(trade.get("strategy") or "UNKNOWN")
            pnl = float(trade.get("pnl", 0.0) or 0.0)
            buckets[(symbol, scenario, strategy)].append(pnl)

        for key, values in buckets.items():
            if not values:
                continue
            avg_pnl = float(sum(values) / len(values))
            # Conservative bounded scaling to avoid unstable behavior.
            self.weights[key] = _clamp(1.0 + (avg_pnl / 100.0), 0.2, 2.0)

    def get_weight(self, symbol: str, scenario: str, strategy: str) -> float:
        return float(self.weights.get((symbol, scenario, strategy), 1.0))

    def is_allowed(self, symbol: str, scenario: str, strategy: str) -> bool:
        return self.get_weight(symbol, scenario, strategy) > 0.3


auto_adjuster = StrategyAutoAdjuster()
