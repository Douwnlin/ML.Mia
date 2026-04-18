from __future__ import annotations

from typing import Mapping

from . import modules
from .ohlcv import validate_candles


class MarketStateEngine:
    def __init__(
        self,
        structure_module=modules.structure,
        momentum_module=modules.momentum,
        volatility_module=modules.volatility,
        mtf_module=modules.mtf,
        min_candles: int | None = None,
    ) -> None:
        self._modules = [
            ("structure", structure_module),
            ("momentum", momentum_module),
            ("volatility", volatility_module),
            ("mtf", mtf_module),
        ]

        derived_min = max(module.MIN_CANDLES for _, module in self._modules)
        self._min_candles = max(min_candles or 0, derived_min)

    def compute(self, candles: list[object]) -> dict[str, float]:
        validate_candles(candles, self._min_candles)

        features: dict[str, float] = {}
        for name, module in self._modules:
            module_features = module.compute(candles)
            self._validate_module_features(name, module_features)

            overlap = set(features).intersection(module_features)
            if overlap:
                keys = ", ".join(sorted(overlap))
                raise ValueError(f"Feature key collision in {name}: {keys}")

            features.update(module_features)

        return features

    def required_candles(self) -> int:
        return self._min_candles

    @staticmethod
    def _validate_module_features(
        module_name: str, features: Mapping[str, object]
    ) -> None:
        if not isinstance(features, Mapping):
            raise ValueError(f"{module_name} must return a dict.")

        for key, value in features.items():
            if isinstance(value, (dict, list, tuple, set)):
                raise ValueError(f"{module_name} feature '{key}' is not flat.")
            if not isinstance(value, (int, float, bool)):
                raise ValueError(f"{module_name} feature '{key}' is not numeric.")
