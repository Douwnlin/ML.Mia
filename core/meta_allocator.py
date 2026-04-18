from statistics import pstdev

from core.strategy_performance import load_performance_by_strategy

MIN_ALLOC = 0.10
MAX_ALLOC = 0.70
MIN_TRADES = 5
LOOKBACK = 20


def weighted_score(pnls: list[float]) -> float:
    if not pnls:
        return 0.0
    if len(pnls) == 1:
        return float(pnls[0])
    n = len(pnls)
    total_w = 0.0
    total = 0.0
    for i, pnl in enumerate(pnls):
        w = 1.0 + (i / max(1, n - 1))
        total += float(pnl) * w
        total_w += w
    return total / max(1e-12, total_w)


def score(pnls: list[float]) -> float:
    if len(pnls) < MIN_TRADES:
        return 0.0
    avg = weighted_score(pnls)
    risk = float(pstdev(pnls)) if len(pnls) > 1 else 0.0
    return float(avg / (risk + 1e-6))


def _clamp_and_normalize(raw_alloc: dict[str, float]) -> dict[str, float]:
    if not raw_alloc:
        return {}
    keys = list(raw_alloc.keys())
    clamped = {k: float(max(MIN_ALLOC, min(MAX_ALLOC, raw_alloc[k]))) for k in keys}
    total = sum(clamped.values())
    if total <= 0:
        equal = 1.0 / max(1, len(keys))
        return {k: equal for k in keys}
    normalized = {k: v / total for k, v in clamped.items()}
    if len(keys) <= 1:
        return normalized

    # One extra pass to respect hard bounds after normalization.
    final = {}
    for k, v in normalized.items():
        final[k] = float(max(MIN_ALLOC, min(MAX_ALLOC, v)))
    total2 = sum(final.values())
    if total2 <= 0:
        equal = 1.0 / max(1, len(keys))
        return {k: equal for k in keys}
    return {k: float(v / total2) for k, v in final.items()}


def compute_allocations(symbol: str, scenario: str, strategies: list[str] | None = None) -> dict[str, float]:
    enabled = [str(s).upper() for s in (strategies or ["TREND", "MR"])]
    by_strategy = load_performance_by_strategy(symbol=symbol, scenario=scenario, lookback=LOOKBACK)
    scores: dict[str, float] = {}
    for strategy in enabled:
        pnls = by_strategy.get(strategy, [])
        s = score(pnls[-LOOKBACK:])
        if s > 0:
            scores[strategy] = float(s)

    if not scores:
        equal = 1.0 / max(1, len(enabled))
        return {strategy: equal for strategy in enabled}

    total = sum(scores.values()) + 1e-9
    raw = {strategy: (scores[strategy] / total) for strategy in enabled if strategy in scores}
    missing = [s for s in enabled if s not in raw]
    if missing:
        remainder = max(0.0, 1.0 - sum(raw.values()))
        spread = remainder / max(1, len(missing))
        for strategy in missing:
            raw[strategy] = spread
    return _clamp_and_normalize(raw)
