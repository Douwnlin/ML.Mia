"""
Numerically stable feature helpers (returns, vol, Sharpe, drawdown, z-scores, momentum/MR scores).
Uses only stdlib math/statistics for portability with slim API images.
"""

from __future__ import annotations

import math
from statistics import mean, pstdev
from typing import Sequence

_EPS = 1e-12


def log_return(p_t: float, p_tm1: float) -> float:
    if p_tm1 <= _EPS or p_t <= _EPS or not math.isfinite(p_t) or not math.isfinite(p_tm1):
        return 0.0
    return float(math.log(p_t / p_tm1))


def simple_return(p_t: float, p_tm1: float) -> float:
    if abs(p_tm1) < _EPS or not math.isfinite(p_t) or not math.isfinite(p_tm1):
        return 0.0
    return float((p_t - p_tm1) / p_tm1)


def returns_from_closes(closes: Sequence[float], log_returns: bool = True) -> list[float]:
    xs = [float(c) for c in closes if c is not None and math.isfinite(float(c)) and float(c) > 0]
    if len(xs) < 2:
        return []
    out: list[float] = []
    for i in range(1, len(xs)):
        if log_returns:
            out.append(log_return(xs[i], xs[i - 1]))
        else:
            out.append(simple_return(xs[i], xs[i - 1]))
    return out


def rolling_volatility(returns: Sequence[float], window: int | None = None) -> float:
    """Population std dev of returns; if window set, use last `window` samples."""
    r = [float(x) for x in returns if math.isfinite(float(x))]
    if window is not None and window > 0:
        r = r[-int(window) :]
    if len(r) < 2:
        return 0.0
    return float(pstdev(r))


def z_score(x: float, mu: float, sigma: float) -> float:
    s = float(sigma)
    if s < _EPS or not math.isfinite(s):
        return 0.0
    return float((float(x) - float(mu)) / s)


def z_score_last(returns: Sequence[float], window: int | None = None) -> float:
    """Z-score of the most recent return vs mean/std of prior window."""
    r = [float(x) for x in returns if math.isfinite(float(x))]
    if len(r) < 3:
        return 0.0
    if window is None or window <= 0:
        window = len(r) - 1
    hist = r[-(window + 1) : -1] if len(r) > window else r[:-1]
    last = r[-1]
    if len(hist) < 2:
        return 0.0
    mu = mean(hist)
    sigma = pstdev(hist)
    return z_score(last, mu, sigma)


def sharpe_ratio(returns: Sequence[float], *, annualization_factor: float = 252.0, rf_per_period: float = 0.0) -> float:
    """
    Sharpe-like ratio: mean(excess) / std * sqrt(annualization_factor).
    For per-trade PnL series, use annualization_factor ~ sqrt(n) damped (caller may pass 1.0).
    """
    r = [float(x) - float(rf_per_period) for x in returns if math.isfinite(float(x))]
    if len(r) < 2:
        return 0.0
    mu = mean(r)
    sigma = pstdev(r)
    if sigma < _EPS:
        return 0.0
    af = max(0.0, float(annualization_factor))
    return float((mu / sigma) * math.sqrt(af))


def drawdown_series(equity: Sequence[float]) -> list[float]:
    """Drawdown at each point as (peak - eq) / peak."""
    eq = [float(x) for x in equity if math.isfinite(float(x))]
    if not eq:
        return []
    peak = eq[0]
    out: list[float] = []
    for v in eq:
        peak = max(peak, v)
        dd = (peak - v) / max(peak, _EPS)
        out.append(float(max(0.0, min(1.0, dd))))
    return out


def max_drawdown(equity: Sequence[float]) -> float:
    dds = drawdown_series(equity)
    return float(max(dds)) if dds else 0.0


def momentum_score(
    closes: Sequence[float],
    short: int = 5,
    long: int = 20,
) -> float:
    """
    Normalized momentum in [-1, 1]: short-horizon log return minus long-horizon,
    scaled with tanh for stability.
    """
    xs = [float(c) for c in closes if c is not None and math.isfinite(float(c)) and float(c) > 0]
    if len(xs) < max(short, long) + 1:
        return 0.0
    r_short = log_return(xs[-1], xs[-1 - short])
    r_long = log_return(xs[-1], xs[-1 - long])
    raw = r_short - r_long
    return float(math.tanh(raw * 25.0))


def mean_reversion_score(z_price_vs_mean: float) -> float:
    """Map z-score vs mean (e.g. vs SMA) to [-1,1]; negative z -> positive MR buy bias."""
    if not math.isfinite(z_price_vs_mean):
        return 0.0
    return float(-math.tanh(float(z_price_vs_mean) / 2.0))


def rolling_mean(returns: Sequence[float], window: int) -> float:
    """Mean of the last `window` returns (log or simple)."""
    r = [float(x) for x in returns if math.isfinite(float(x))]
    if window <= 0 or not r:
        return 0.0
    w = r[-window:]
    return float(mean(w))


def sample_skewness(x: Sequence[float]) -> float:
    """Sample skewness (adjustment n/(n-1)(n-2)); 0 if undefined."""
    xs = [float(v) for v in x if math.isfinite(float(v))]
    n = len(xs)
    if n < 3:
        return 0.0
    m = mean(xs)
    s = pstdev(xs)
    if s < _EPS:
        return 0.0
    adj = n / max((n - 1) * (n - 2), _EPS)
    m3 = sum((v - m) ** 3 for v in xs)
    return float(adj * m3 / (s**3))


def kurtosis_excess_fisher(x: Sequence[float]) -> float:
    """Excess kurtosis (Fisher); normal => 0. Requires n >= 4."""
    xs = [float(v) for v in x if math.isfinite(float(v))]
    n = len(xs)
    if n < 4:
        return 0.0
    m = mean(xs)
    s = pstdev(xs)
    if s < _EPS:
        return 0.0
    m4 = sum((v - m) ** 4 for v in xs) / n
    kurt = m4 / (s**4) - 3.0
    return float(max(-10.0, min(10.0, kurt)))


def ewma_volatility(
    returns: Sequence[float],
    *,
    lam: float = 0.94,
    annualization_factor: float = 252.0,
) -> float:
    """
    RiskMetrics-style EWMA variance on squared returns: h_t = lam*h_{t-1} + (1-lam)*r_{t-1}^2.
    Returns annualized vol sqrt(h) * sqrt(af) for comparability with simple rolling vol.
    """
    r = [float(x) for x in returns if math.isfinite(float(x))]
    if len(r) < 2:
        return 0.0
    lam = max(0.01, min(0.999, float(lam)))
    h = r[0] ** 2
    for i in range(1, len(r)):
        h = lam * h + (1.0 - lam) * (r[i - 1] ** 2)
    h = max(h, 0.0)
    af = max(0.0, float(annualization_factor))
    return float(math.sqrt(h) * math.sqrt(af))
