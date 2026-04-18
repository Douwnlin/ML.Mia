"""
In-memory per-strategy performance for dynamic selection (decay + regime splits).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from core.runtime_health import traced

_DECAY = 0.985
_BOOST_WIN = 0.045
_BOOST_LOSS = -0.038
_REGIME_DECAY = 0.992


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(x)))


@dataclass
class StrategyPerformanceRow:
    name: str
    trades: int = 0
    wins: int = 0
    pnl_sum: float = 0.0
    recent_performance: float = 0.5
    pnls_tail: list[float] = field(default_factory=list)
    regime_performance: dict[str, float] = field(
        default_factory=lambda: {"TREND": 0.5, "RANGE": 0.5, "HIGH_VOL": 0.5}
    )

    def win_rate(self) -> float:
        if self.trades <= 0:
            return 0.5
        return float(self.wins) / float(self.trades)

    def to_dict(self) -> dict[str, Any]:
        sh = self._sharpe_tail()
        return {
            "name": self.name,
            "win_rate": round(self.win_rate(), 4),
            "pnl": round(float(self.pnl_sum), 4),
            "sharpe": round(sh, 4),
            "recent_performance": round(float(self.recent_performance), 4),
            "regime_performance": {k: round(float(v), 4) for k, v in self.regime_performance.items()},
            "trades": int(self.trades),
        }

    def _sharpe_tail(self) -> float:
        xs = self.pnls_tail[-40:]
        if len(xs) < 4:
            return 0.0
        mu = sum(xs) / len(xs)
        var = sum((x - mu) ** 2 for x in xs) / max(1, len(xs))
        sig = math.sqrt(var + 1e-12)
        return float(mu / sig)


_rows: dict[str, StrategyPerformanceRow] = {}


def _row(name: str) -> StrategyPerformanceRow:
    k = str(name).lower()
    if k not in _rows:
        _rows[k] = StrategyPerformanceRow(name=k)
    return _rows[k]


def snapshot_all() -> dict[str, Any]:
    return {k: v.to_dict() for k, v in sorted(_rows.items())}


def get_sharpe_tail(strategy_name: str) -> float:
    """Recent trade Sharpe-like ratio from the performance tracker (can be negative)."""
    return float(_row(strategy_name)._sharpe_tail())


def performance_score(name: str, regime: str) -> float:
    r = _row(name)
    reg = str(regime or "TREND").upper()
    rp = float(r.regime_performance.get(reg, r.recent_performance))
    wr = r.win_rate()
    sh = math.tanh(r._sharpe_tail())
    return _clamp(0.35 * r.recent_performance + 0.35 * rp + 0.2 * wr + 0.1 * sh, 0.0, 1.0)


@traced("strategy_performance_tracker.record")
def record_trade_result(strategy_name: str, regime: str, pnl: float) -> None:
    """Call after each closed trade."""
    r = _row(strategy_name)
    reg = str(regime or "TREND").upper()
    if reg not in r.regime_performance:
        r.regime_performance[reg] = 0.5

    r.trades += 1
    if float(pnl) > 0:
        r.wins += 1
    r.pnl_sum += float(pnl)
    r.pnls_tail.append(float(pnl))
    r.pnls_tail = r.pnls_tail[-80:]

    r.recent_performance *= _DECAY
    r.recent_performance += _BOOST_WIN if float(pnl) > 0 else _BOOST_LOSS
    r.recent_performance = _clamp(r.recent_performance, 0.0, 1.0)

    for k in list(r.regime_performance.keys()):
        r.regime_performance[k] *= _REGIME_DECAY
    bump = 0.04 if float(pnl) > 0 else -0.035
    r.regime_performance[reg] = _clamp(float(r.regime_performance.get(reg, 0.5)) + bump, 0.0, 1.0)


def adaptation_weight(
    strategy_name: str,
    *,
    win_rate_floor: float = 0.34,
    min_trades_disable: int = 10,
) -> float:
    """Reduce weight for persistently bad strategies; boost strong recent."""
    r = _row(strategy_name)
    if r.trades < 3:
        return 1.0
    wr = r.win_rate()
    if r.trades >= min_trades_disable and wr < win_rate_floor and r.pnl_sum < 0:
        return 0.25
    if r.recent_performance > 0.62 and wr >= 0.45:
        return 1.18
    return 1.0


def regime_boost_multiplier(strategy_name: str, regime: str) -> float:
    reg = str(regime or "TREND").upper()
    r = _row(strategy_name)
    rp = float(r.regime_performance.get(reg, 0.5))
    if rp > 0.58:
        return 1.0 + 0.22 * (rp - 0.58)
    if rp < 0.42:
        return max(0.55, 1.0 - 0.35 * (0.42 - rp))
    return 1.0


def clear_all() -> None:
    _rows.clear()
