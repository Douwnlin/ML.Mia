from __future__ import annotations

from collections.abc import Mapping

import numpy as np

from .feature_vector import build_feature_vector
from .scenario_model import ScenarioModel


SCENARIOS = (
    "trend_continuation",
    "pullback_then_continue",
    "range_rotation",
    "volatility_expansion",
    "reversal_risk",
)


class ScenarioGenerator:
    def __init__(self, model_path: str | None = None) -> None:
        self.model: ScenarioModel | None = None
        if model_path:
            self.load_model(model_path)

    def load_model(self, path: str) -> None:
        try:
            self.model = ScenarioModel.load(path)
        except Exception:
            self.model = None

    def predict_proba(self, market_state: Mapping[str, float]) -> dict[str, float]:
        if self.model is not None:
            try:
                vector = build_feature_vector(
                    market_state,
                    feature_order=self.model.feature_order,
                    normalization=self.model.normalization,
                )
                probas = self.model.model.predict_proba([vector])[0]
                return {
                    str(label): float(prob)
                    for label, prob in zip(self.model.model.classes_, probas)
                }
            except Exception:
                pass

        return self._deterministic_proba(market_state)

    def _deterministic_proba(self, market_state: Mapping[str, float]) -> dict[str, float]:
        trend_strength = abs(float(market_state.get("structure_trend_strength", 0.0)))
        trend_dir = float(market_state.get("structure_trend_direction", 0.0))
        trend_age = float(market_state.get("structure_trend_age", 0.0))
        range_width_pct = float(market_state.get("structure_range_width_pct", 0.0))
        compression_ratio = float(market_state.get("structure_compression_ratio", 1.0))

        momentum_rsi = float(market_state.get("momentum_rsi", 50.0))
        momentum_roc = float(market_state.get("momentum_rate_of_change", 0.0))
        momentum_acc = float(market_state.get("momentum_acceleration", 0.0))

        vol_atr_pct = float(market_state.get("volatility_atr_pct", 0.0))
        vol_realized = float(market_state.get("volatility_realized", 0.0))
        vol_regime = float(market_state.get("volatility_regime", 0.0))

        mtf_alignment = float(market_state.get("mtf_alignment_score", 0.0))

        trend_score = (
            trend_strength
            + max(0.0, mtf_alignment) * 0.5
            + max(0.0, momentum_roc) * 0.5
            + max(0.0, trend_age / 20.0)
        )

        pullback_score = (
            trend_strength * 0.7
            + max(0.0, -momentum_acc) * 0.6
            + max(0.0, (50.0 - momentum_rsi) / 50.0)
        )

        range_score = (
            max(0.0, 1.0 - min(1.0, range_width_pct / 2.0))
            + max(0.0, 1.0 - min(1.0, compression_ratio))
        )

        vol_score = (
            max(0.0, vol_regime)
            + min(1.0, vol_atr_pct / 2.0)
            + min(1.0, vol_realized * 10.0)
        )

        reversal_score = (
            max(0.0, -trend_dir * momentum_roc)
            + max(0.0, -momentum_acc)
            + max(0.0, (momentum_rsi - 60.0) / 40.0)
        )

        scores = np.array(
            [
                trend_score,
                pullback_score,
                range_score,
                vol_score,
                reversal_score,
            ],
            dtype=float,
        )

        if not np.isfinite(scores).all() or scores.sum() <= 0:
            probs = np.ones(len(SCENARIOS), dtype=float) / len(SCENARIOS)
        else:
            probs = scores / scores.sum()

        return {label: float(prob) for label, prob in zip(SCENARIOS, probs)}
