"""
Reward shaping for exit learning: prefer high profit with low path drawdown, not profit alone.

`max_drawdown` is the worst unrealized PnL reached during the trade (USD, typically <= 0).

Layered objective (optional): regime-specific trade penalty + portfolio-aware term + Sharpe bonus.
"""

from __future__ import annotations

import math

import numpy as np

from core.ml.regime import regime_drawdown_coef


def compute_exit_reward(
    pnl: float,
    max_drawdown: float,
    *,
    holding_time_hours: float = 0.0,
    trend_alignment: float = 0.0,
    drawdown_coef: float = 0.5,
    time_coef: float = 0.01,
    alignment_coef: float = 2.0,
) -> float:
    """
    Raw reward (unbounded). Higher is better.

    - Penalizes adverse excursion (`max_drawdown` should be <= 0; we use magnitude of pain).
    - Small penalty per hour held (discourages sitting forever when optional).
    - Bonus when strategy side aligns with the position (-1..1 × coef).
    """
    p = float(pnl)
    # Worst unrealized loss during trade: e.g. -8 USD → penalty uses 8
    dd = float(max_drawdown)
    dd_mag = max(0.0, -dd)
    risk_penalty = drawdown_coef * dd_mag
    time_penalty = time_coef * max(0.0, float(holding_time_hours))
    align_bonus = alignment_coef * max(-1.0, min(1.0, float(trend_alignment)))
    return p - risk_penalty - time_penalty + align_bonus


def normalize_reward(r: float, scale: float = 10.0) -> float:
    """Squash raw reward for stable targets (tanh)."""
    s = max(float(scale), 1e-9)
    return math.tanh(float(r) / s)


def logistic_label_from_reward(r: float, scale: float = 10.0) -> float:
    """Map shaped reward to [0, 1] for the logistic exit head."""
    nr = normalize_reward(r, scale=scale)
    return max(0.0, min(1.0, (nr + 1.0) * 0.5))


def rolling_sharpe(returns: list[float], *, max_window: int = 50, min_n: int = 3) -> float:
    """Sample Sharpe on recent closed trade PnLs (dimensionless; not annualized)."""
    if len(returns) < min_n:
        return 0.0
    arr = np.asarray(returns[-max_window:], dtype=np.float64)
    m = float(np.mean(arr))
    s = float(np.std(arr, ddof=0))
    if s < 1e-12:
        return 0.0
    return m / s


def compute_layered_exit_reward(
    pnl: float,
    max_drawdown: float,
    regime: str,
    *,
    portfolio_drawdown: float,
    portfolio_vol: float,
    recent_returns_before_this_trade: list[float],
    holding_time_hours: float = 0.0,
    trend_alignment: float = 0.0,
    trade_weight: float = 0.6,
    sharpe_coef: float = 2.0,
    time_coef: float = 0.01,
    alignment_coef: float = 2.0,
) -> float:
    """
    Combined objective:
      trade_weight * (regime-aware trade score)
      + (1 - trade_weight) * (pnl - portfolio penalties)
      + sharpe_coef * Sharpe(recent returns, excluding current close)
      + small time / alignment adjustments (same spirit as single-layer reward).
    """
    dd_mag = max(0.0, -float(max_drawdown))
    tr = float(pnl) - regime_drawdown_coef(regime) * dd_mag
    pr = float(pnl) - 0.5 * float(portfolio_drawdown) - 0.2 * float(portfolio_vol)
    tw = float(trade_weight)
    base = tw * tr + (1.0 - tw) * pr
    base -= float(time_coef) * max(0.0, float(holding_time_hours))
    base += float(alignment_coef) * max(-1.0, min(1.0, float(trend_alignment)))
    sh = rolling_sharpe(list(recent_returns_before_this_trade))
    return base + float(sharpe_coef) * sh


def append_rl_trade_return(rc: dict, pnl: float, max_len: int = 50) -> dict:
    """Append closed-trade PnL for rolling Sharpe (call after learning step for this trade)."""
    out = dict(rc)
    arr = list(out.get("rl_recent_returns") or [])
    arr.append(float(pnl))
    out["rl_recent_returns"] = arr[-max_len:]
    return out
