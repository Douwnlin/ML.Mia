import math
from collections import defaultdict
from statistics import pstdev

from core.meta_memory import load_memory
from quant.feature_engine import sharpe_ratio as quant_sharpe
from core.runtime_health import traced

MIN_SAMPLES = 5
FALLBACK_STRATEGY = "TREND"


def _scenario_family(name: str) -> str:
    raw = str(name or "").upper()
    if "TREND" in raw:
        return "TREND"
    if "RANGE" in raw:
        return "RANGE"
    if "VOLATILE" in raw:
        return "VOLATILE"
    return raw or "UNKNOWN"


def weighted_avg(pnls: list[float]) -> float:
    if not pnls:
        return 0.0
    if len(pnls) == 1:
        return float(pnls[0])
    total_w = 0.0
    total = 0.0
    n = len(pnls)
    for i, pnl in enumerate(pnls):
        weight = 1.0 + (i / max(1, n - 1))
        total += float(pnl) * weight
        total_w += weight
    return total / max(1e-12, total_w)


def score(pnls: list[float]) -> float:
    if not pnls:
        return 0.0
    avg = weighted_avg(pnls)
    std = float(pstdev(pnls)) if len(pnls) > 1 else 0.0
    stability = 1.0 / (1.0 + std)
    base = float(avg * stability)
    if len(pnls) < 2:
        return base
    # Sharpe-like on per-trade PnL; logistic maps to probability-style weight (quant/stat_models.json)
    af = min(float(len(pnls)), 30.0) / 10.0
    sh = float(quant_sharpe(pnls, annualization_factor=af, rf_per_period=0.0))
    sh = max(-4.0, min(4.0, sh))
    prob_boost = 1.0 / (1.0 + math.exp(-sh))
    return float(base * (0.62 + 0.38 * prob_boost))


def _feature_importance_scale() -> float:
    """Up-weight meta scores when learned feature importance is high (self-evaluating stack)."""
    try:
        from core.feature_importance import ranked_features

        r = ranked_features()
        if len(r) < 3:
            return 1.0
        avg_imp = sum(float(x.get("importance", 0.0)) for x in r) / len(r)
        return float(0.86 + 0.28 * max(0.0, min(1.0, avg_imp)))
    except Exception:
        return 1.0


@traced("meta_engine.evaluate")
def evaluate(symbol: str | None = None, min_samples: int = MIN_SAMPLES) -> dict:
    memory = load_memory(symbol=symbol, limit=4000)
    stats = defaultdict(lambda: defaultdict(list))
    for row in memory:
        scenario = _scenario_family(str(row.get("scenario", "")))
        strategy = str(row.get("strategy", "")).upper()
        pnl = float(row.get("pnl", 0.0) or 0.0)
        if not strategy:
            continue
        stats[scenario][strategy].append(pnl)

    imp_scale = _feature_importance_scale()
    results = {}
    for scenario, by_strategy in stats.items():
        results[scenario] = {}
        for strategy, pnl_list in by_strategy.items():
            if len(pnl_list) < int(min_samples):
                continue
            results[scenario][strategy] = {
                "score": score(pnl_list) * imp_scale,
                "avg": weighted_avg(pnl_list),
                "trades": len(pnl_list),
            }
    return results


def select_strategy(symbol: str, scenario: str, fallback: str = FALLBACK_STRATEGY, min_samples: int = MIN_SAMPLES) -> str:
    scenario_key = _scenario_family(scenario)
    results = evaluate(symbol=symbol, min_samples=min_samples)
    if scenario_key not in results or not results[scenario_key]:
        return fallback
    best = max(results[scenario_key].items(), key=lambda item: float(item[1].get("score", 0.0)))
    return str(best[0] or fallback)


def strategy_snapshot(symbol: str, scenario: str, min_samples: int = MIN_SAMPLES) -> dict:
    scenario_key = _scenario_family(scenario)
    results = evaluate(symbol=symbol, min_samples=min_samples)
    scenario_stats = results.get(scenario_key, {})
    selected = select_strategy(symbol=symbol, scenario=scenario_key, min_samples=min_samples)
    ordered = sorted(
        [
            {
                "strategy": strategy,
                "score": float(meta.get("score", 0.0)),
                "avg": float(meta.get("avg", 0.0)),
                "trades": int(meta.get("trades", 0)),
            }
            for strategy, meta in scenario_stats.items()
        ],
        key=lambda item: item["score"],
        reverse=True,
    )
    return {
        "scenario": scenario_key,
        "selected_strategy": selected,
        "strategies": ordered,
        "min_samples": int(min_samples),
    }
