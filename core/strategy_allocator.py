"""
Capital allocation weights: confidence × Sharpe × regime alignment (normalized).
"""

from __future__ import annotations

import math
from typing import Any

from core.runtime_health import traced
from core.strategy_registry import StrategySpec, get_strategy
from core.strategy_performance_tracker import get_sharpe_tail


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(x)))


def sharpe_component(strategy_name: str) -> float:
    """Non-negative Sharpe scale for allocation (uses recent PnL tail)."""
    sh = float(get_sharpe_tail(str(strategy_name).lower()))
    return _clamp(0.45 + 0.55 * math.tanh(sh), 0.35, 1.35)


def regime_alignment_multiplier(
    spec: StrategySpec | None,
    current_regime: str,
    predicted_regime: str,
    predict_confidence: float,
) -> float:
    cur = str(current_regime or "TREND").upper()
    pred = str(predicted_regime or cur).upper()
    pc = _clamp(float(predict_confidence), 0.0, 1.0)
    if spec is None:
        return 1.0
    exp = [str(x).upper() for x in spec.expected_regime]
    m = 1.0
    if cur in exp or (spec.type == "UNIVERSAL" and "HIGH_VOL" in exp and cur == "HIGH_VOL"):
        m *= 1.06
    if pred in exp:
        m *= 1.0 + 0.14 * pc
    if pred != cur and pc > 0.48:
        m *= 0.86
    return _clamp(m, 0.55, 1.22)


@traced("strategy_allocator.allocate")
def compute_capital_allocation(
    strategy_names: list[str],
    confidences: dict[str, float],
    *,
    current_regime: str,
    predicted_regime: str,
    predict_confidence: float,
    bar_sharpe: float,
    blend_weights: dict[str, float] | None = None,
) -> dict[str, Any]:
    """
    allocation_weight[name] ∝ confidence × sharpe_component × regime_score × (optional blend weight).
    """
    raw: dict[str, float] = {}
    bar_sh = max(0.25, 0.65 + 0.35 * math.tanh(float(bar_sharpe)))
    for name in strategy_names:
        nm = str(name).lower()
        spec = get_strategy(nm)
        conf = _clamp(float(confidences.get(nm, confidences.get(name, 0.5))), 0.06, 1.0)
        sh = sharpe_component(nm) * bar_sh
        reg_m = regime_alignment_multiplier(spec, current_regime, predicted_regime, predict_confidence)
        bw = float(blend_weights.get(nm, blend_weights.get(name, 1.0))) if blend_weights else 1.0
        raw[nm] = max(1e-6, conf * sh * reg_m * max(0.15, bw))

    s = sum(raw.values()) or 1.0
    norm = {k: float(v) / s for k, v in raw.items()}

    if len(norm) == 1:
        pos_mult = 1.0
    else:
        pos_mult = float(max(norm.values()))

    return {
        "weights": {k: round(v, 4) for k, v in norm.items()},
        "position_multiplier": round(_clamp(pos_mult * (0.82 + 0.18 * predict_confidence), 0.35, 1.12), 4),
        "raw": {k: round(float(v), 6) for k, v in raw.items()},
    }


def blended_position_multiplier(alloc: dict[str, Any], blend_weights: dict[str, float] | None) -> float:
    """Weighted average of allocation weights using blend weights."""
    wmap = alloc.get("weights") or {}
    if not blend_weights:
        return float(alloc.get("position_multiplier", 1.0))
    num = 0.0
    den = 1e-9
    for k, bw in blend_weights.items():
        kk = str(k).lower()
        aw = float(wmap.get(kk, wmap.get(k, 0.0)))
        num += aw * float(bw)
        den += float(bw)
    return _clamp(float(alloc.get("position_multiplier", 1.0)) * (num / den) * 1.05, 0.35, 1.15)
