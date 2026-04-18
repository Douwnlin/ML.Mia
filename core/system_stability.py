"""
Weighted and simple stability scores from runtime health (0 = broken, 100 = healthy).

The score drops only for **OFFLINE** or **ERROR**. **ONLINE** and **IDLE** receive full credit.
"""

from __future__ import annotations

from typing import Any, Literal

from core.runtime_health import get_runtime_health

StabilityMode = Literal["FULL", "REDUCED", "DEFENSIVE", "HALT"]

DEFAULT_WEIGHT = 1

# Critical paths weigh more; unlisted names default to 1.
STABILITY_WEIGHTS: dict[str, int] = {
    "Brain.decide": 3,
    "ExecutionRouter.execute": 5,
    "broadcast_loop": 2,
    "broadcast_decisions_per_client": 2,
    "fetch_multi_tf": 2,
    "OrderManager.submit_order": 2,
    "ensemble_engine.combine": 2,
    "regime_engine.classify": 1,
    "risk_scoring.risk_weighted_decision": 2,
    "strategy_selector_engine.select": 2,
    "strategy_performance_tracker.record": 1,
    "regime_predictor.predict": 1,
    "strategy_blender.blend": 2,
    "strategy_allocator.allocate": 1,
    "apply_multi_tf_to_ensemble": 2,
    "build_latest_decision": 1,
    "scan_markets": 1,
    "compute_score": 1,
    "meta_engine.evaluate": 1,
    "ExecutionModel.execute_entry": 2,
    "risk.can_open_position": 2,
    "CooldownEngine.is_on_cooldown": 1,
    "execution_gate.micro_structure_ok": 1,
}


def _status_weight(st: str) -> float:
    """Full weight unless the row is OFFLINE or ERROR."""
    u = str(st).upper()
    if u in ("OFFLINE", "ERROR"):
        return 0.0
    return 1.0


def get_simple_stability_pct() -> int:
    health = get_runtime_health()
    if not health:
        return 0
    score = 0.0
    n = len(health)
    for fn in health:
        st = str(fn.get("status", "") or "")
        score += _status_weight(st)
    if n <= 0:
        return 100
    return int(round(100.0 * score / n))


def get_weighted_stability_pct() -> int:
    health = get_runtime_health()
    total_w = 0.0
    earned = 0.0
    for fn in health:
        name = str(fn.get("name", ""))
        w = float(STABILITY_WEIGHTS.get(name, DEFAULT_WEIGHT))
        total_w += w
        st = str(fn.get("status", "") or "")
        earned += w * _status_weight(st)
    if total_w <= 0:
        return 100
    return int(round(100.0 * earned / total_w))


def get_stability_mode(score: int) -> StabilityMode:
    if score > 85:
        return "FULL"
    if score > 65:
        return "REDUCED"
    if score > 40:
        return "DEFENSIVE"
    return "HALT"


def get_stability_snapshot() -> dict[str, Any]:
    w = get_weighted_stability_pct()
    return {
        "stability_score": w,
        "stability_simple_score": get_simple_stability_pct(),
        "stability_mode": get_stability_mode(w),
    }
