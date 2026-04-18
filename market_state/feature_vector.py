from __future__ import annotations

from collections.abc import Mapping, Sequence

import numpy as np


def build_feature_vector(
    market_state: Mapping[str, float],
    feature_order: Sequence[str] | None = None,
    normalization: Mapping[str, tuple[float, float]] | None = None,
) -> np.ndarray:
    """
    Build a deterministic feature vector with optional z-score normalization.
    - feature_order: explicit ordering; defaults to sorted keys.
    - normalization: dict of feature -> (mean, std).
    """
    if feature_order is None:
        feature_order = sorted(market_state.keys())

    vector = np.zeros(len(feature_order), dtype=float)
    for idx, key in enumerate(feature_order):
        if key not in market_state:
            raise ValueError(f"Missing feature '{key}' in market_state.")
        value = market_state[key]
        if not isinstance(value, (int, float, bool)):
            raise ValueError(f"Feature '{key}' is not numeric.")
        vector[idx] = float(value)

    if normalization:
        means = np.zeros_like(vector)
        stds = np.ones_like(vector)
        for idx, key in enumerate(feature_order):
            if key in normalization:
                mean, std = normalization[key]
                means[idx] = float(mean)
                stds[idx] = float(std) if std != 0 else 1.0
        vector = (vector - means) / stds

    return vector
