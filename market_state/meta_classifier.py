from __future__ import annotations

from collections.abc import Mapping


SCENARIOS = (
    "trend_continuation",
    "pullback_then_continue",
    "range_rotation",
    "volatility_expansion",
    "reversal_risk",
)

STRATEGIES = (
    "trend_following_long",
    "trend_following_short",
    "breakout",
    "mean_reversion_long",
    "mean_reversion_short",
)

SCENARIO_STRATEGY_WEIGHTS: dict[str, dict[str, float]] = {
    "trend_continuation": {
        "trend_following_long": 1.0,
        "trend_following_short": 1.0,
        "breakout": 0.6,
        "mean_reversion_long": 0.0,
        "mean_reversion_short": 0.0,
    },
    "pullback_then_continue": {
        "trend_following_long": 0.8,
        "trend_following_short": 0.8,
        "breakout": 0.2,
        "mean_reversion_long": 0.6,
        "mean_reversion_short": 0.0,
    },
    "range_rotation": {
        "trend_following_long": 0.0,
        "trend_following_short": 0.0,
        "breakout": 0.0,
        "mean_reversion_long": 0.9,
        "mean_reversion_short": 0.9,
    },
    "volatility_expansion": {
        "trend_following_long": 0.7,
        "trend_following_short": 0.7,
        "breakout": 1.0,
        "mean_reversion_long": 0.0,
        "mean_reversion_short": 0.0,
    },
    "reversal_risk": {
        "trend_following_long": 0.0,
        "trend_following_short": 0.0,
        "breakout": 0.0,
        "mean_reversion_long": 0.7,
        "mean_reversion_short": 0.7,
    },
}


class MetaClassifier:
    def __init__(
        self,
        *,
        min_scenario_confidence: float = 0.35,
        min_performance: float = 0.0,
        max_drawdown: float = 0.05,
        drawdown_penalty: float = 2.0,
    ) -> None:
        self.min_scenario_confidence = min_scenario_confidence
        self.min_performance = min_performance
        self.max_drawdown = max_drawdown
        self.drawdown_penalty = drawdown_penalty

    def select_strategy(
        self,
        scenario_probs: Mapping[str, float],
        strategy_performance: Mapping[str, float | Mapping[str, float]],
    ) -> str | None:
        if not scenario_probs:
            return None

        scenario, confidence = max(
            scenario_probs.items(), key=lambda item: float(item[1])
        )
        if float(confidence) < self.min_scenario_confidence:
            return None

        expected_scores: dict[str, float] = {}
        for strategy in STRATEGIES:
            scenario_weight = 0.0
            for scen, prob in scenario_probs.items():
                weight = SCENARIO_STRATEGY_WEIGHTS.get(scen, {}).get(strategy, 0.0)
                scenario_weight += float(prob) * weight

            perf_score, drawdown = self._performance_score(
                strategy_performance.get(strategy)
            )
            if perf_score < self.min_performance:
                continue
            if drawdown is not None and drawdown > self.max_drawdown:
                continue

            expected_scores[strategy] = scenario_weight * perf_score

        if not expected_scores:
            return None

        best_strategy = max(
            expected_scores.items(), key=lambda item: (item[1], item[0])
        )[0]
        if expected_scores[best_strategy] <= 0:
            return None
        return best_strategy

    def _performance_score(
        self, perf: float | Mapping[str, float] | None
    ) -> tuple[float, float | None]:
        if perf is None:
            return 0.0, None
        if isinstance(perf, Mapping):
            ret = float(perf.get("return", 0.0))
            drawdown = float(perf.get("drawdown", 0.0))
            score = ret - (drawdown * self.drawdown_penalty)
            return score, drawdown
        return float(perf), None
