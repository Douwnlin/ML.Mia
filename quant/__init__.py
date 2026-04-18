"""Quantitative finance primitives: features, signals, and ML-ready vectors for Mia."""

from quant.feature_engine import (
    drawdown_series,
    ewma_volatility,
    kurtosis_excess_fisher,
    log_return,
    max_drawdown,
    mean_reversion_score,
    momentum_score,
    returns_from_closes,
    rolling_mean,
    rolling_volatility,
    sample_skewness,
    sharpe_ratio,
    simple_return,
    z_score,
    z_score_last,
)
from quant.feature_vector import build_ml_feature_vector
from quant.probability import (
    bernoulli_variance,
    expected_value,
    logistic_from_score,
    trade_ev_binary,
)
from quant.signal_engine import (
    combine_quant_signals,
    mean_reversion_signal,
    momentum_signal,
    volatility_regime_signal,
)

__all__ = [
    "returns_from_closes",
    "log_return",
    "simple_return",
    "rolling_volatility",
    "z_score",
    "z_score_last",
    "sharpe_ratio",
    "drawdown_series",
    "max_drawdown",
    "momentum_score",
    "mean_reversion_score",
    "build_ml_feature_vector",
    "mean_reversion_signal",
    "momentum_signal",
    "volatility_regime_signal",
    "combine_quant_signals",
    "rolling_mean",
    "sample_skewness",
    "kurtosis_excess_fisher",
    "ewma_volatility",
    "expected_value",
    "bernoulli_variance",
    "trade_ev_binary",
    "logistic_from_score",
]
