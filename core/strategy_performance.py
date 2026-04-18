from collections import defaultdict

from core.meta_memory import load_memory, log_trade


def _norm_strategy(name: str) -> str:
    raw = str(name or "").upper()
    if "TREND" in raw:
        return "TREND"
    if "MR" in raw or "MEAN_REVERSION" in raw:
        return "MR"
    return raw


def _norm_scenario(name: str) -> str:
    raw = str(name or "").upper()
    if "TREND" in raw:
        return "TREND"
    if "RANGE" in raw:
        return "RANGE"
    if "VOLATILE" in raw:
        return "VOLATILE"
    return raw or "UNKNOWN"


def update_performance(strategy: str, scenario: str, pnl: float, symbol: str) -> None:
    log_trade(symbol=symbol, scenario=_norm_scenario(scenario), strategy=_norm_strategy(strategy), pnl=float(pnl))


def load_performance_by_strategy(symbol: str, scenario: str, lookback: int = 50) -> dict[str, list[float]]:
    rows = load_memory(symbol=symbol, scenario=_norm_scenario(scenario), limit=max(lookback, 20) * 10)
    grouped: dict[str, list[float]] = defaultdict(list)
    for row in rows:
        strategy = _norm_strategy(str(row.get("strategy", "")))
        grouped[strategy].append(float(row.get("pnl", 0.0) or 0.0))
    for strategy in list(grouped.keys()):
        grouped[strategy] = grouped[strategy][-max(1, int(lookback)) :]
    return dict(grouped)
