from __future__ import annotations

from collections.abc import Mapping, Sequence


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


def _is_range_regime(
    market_state: Mapping[str, float],
    range_width_threshold_pct: float,
    compression_threshold: float,
) -> bool:
    range_width = float(market_state.get("structure_range_width_pct", 999.0))
    compression = float(market_state.get("structure_compression_ratio", 1.0))
    return (range_width <= range_width_threshold_pct) and (
        compression <= compression_threshold
    )


def _is_vol_expansion(
    market_state: Mapping[str, float],
    scenario: str,
) -> bool:
    vol_regime = float(market_state.get("volatility_regime", 0.0))
    return scenario == "volatility_expansion" or vol_regime > 0


def map_scenario_to_strategies(
    scenario: str,
    market_state: Mapping[str, float],
    *,
    volatility_threshold: float = 0.012,
    use_vol_feature: str = "volatility_realized",
    range_width_threshold_pct: float = 1.5,
    compression_threshold: float = 0.9,
) -> dict[str, bool]:
    """
    Map a scenario to allowed strategies with regime constraints.
    - Trend strategies disabled in range regimes.
    - Mean reversion disabled during volatility expansion.
    - Short-side MR allowed only when volatility < threshold.
    """
    if scenario not in SCENARIOS:
        raise ValueError(f"Unknown scenario: {scenario}")

    vol_value = float(market_state.get(use_vol_feature, 0.0))
    range_regime = _is_range_regime(
        market_state, range_width_threshold_pct, compression_threshold
    )
    vol_expansion = _is_vol_expansion(market_state, scenario)

    trend_allowed = not range_regime
    mr_allowed = not vol_expansion
    mr_short_allowed = mr_allowed and (vol_value < volatility_threshold)

    base = {
        "trend_continuation": {
            "trend_following_long": True,
            "trend_following_short": True,
            "breakout": True,
            "mean_reversion_long": False,
            "mean_reversion_short": False,
        },
        "pullback_then_continue": {
            "trend_following_long": True,
            "trend_following_short": True,
            "breakout": False,
            "mean_reversion_long": True,
            "mean_reversion_short": False,
        },
        "range_rotation": {
            "trend_following_long": False,
            "trend_following_short": False,
            "breakout": False,
            "mean_reversion_long": True,
            "mean_reversion_short": True,
        },
        "volatility_expansion": {
            "trend_following_long": True,
            "trend_following_short": True,
            "breakout": True,
            "mean_reversion_long": False,
            "mean_reversion_short": False,
        },
        "reversal_risk": {
            "trend_following_long": False,
            "trend_following_short": False,
            "breakout": False,
            "mean_reversion_long": True,
            "mean_reversion_short": True,
        },
    }

    allowed = base[scenario].copy()

    if not trend_allowed:
        allowed["trend_following_long"] = False
        allowed["trend_following_short"] = False
        allowed["breakout"] = False

    if not mr_allowed:
        allowed["mean_reversion_long"] = False
        allowed["mean_reversion_short"] = False

    if not mr_short_allowed:
        allowed["mean_reversion_short"] = False

    return allowed


def allowed_strategies(
    scenario: str,
    market_state: Mapping[str, float],
    **kwargs: float,
) -> list[str]:
    mapping = map_scenario_to_strategies(scenario, market_state, **kwargs)
    return [name for name, allowed in mapping.items() if allowed]
