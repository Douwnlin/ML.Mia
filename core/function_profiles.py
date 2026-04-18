"""
Per-function activity expectations for health display (ONLINE / IDLE / OFFLINE / ERROR).

IDLE = not invoked recently but allowed for this path (e.g. per-trade, event-driven).
OFFLINE = expected to be active but stale or never called when it should be.
"""

from __future__ import annotations

from typing import Literal, TypedDict

ExpectedFrequency = Literal["continuous", "per_trade", "on_demand", "conditional", "event"]


class FunctionProfile(TypedDict):
    expected_frequency: ExpectedFrequency
    idle_allowed: bool


# Keys must stay aligned with CORE_RUNTIME_ROWS in core.runtime_health.
FUNCTION_PROFILES: dict[str, FunctionProfile] = {
    # Continuous — should tick every sim / health window
    "Brain.decide": {"expected_frequency": "continuous", "idle_allowed": False},
    "build_latest_decision": {"expected_frequency": "continuous", "idle_allowed": False},
    "scan_markets": {"expected_frequency": "on_demand", "idle_allowed": True},
    "fetch_multi_tf": {"expected_frequency": "continuous", "idle_allowed": False},
    "compute_score": {"expected_frequency": "continuous", "idle_allowed": False},
    "apply_multi_tf_to_ensemble": {"expected_frequency": "continuous", "idle_allowed": False},
    "meta_engine.evaluate": {"expected_frequency": "continuous", "idle_allowed": False},
    "ensemble_engine.combine": {"expected_frequency": "continuous", "idle_allowed": False},
    "regime_engine.classify": {"expected_frequency": "continuous", "idle_allowed": False},
    "risk_scoring.risk_weighted_decision": {"expected_frequency": "continuous", "idle_allowed": False},
    "strategy_selector_engine.select": {"expected_frequency": "continuous", "idle_allowed": False},
    "strategy_performance_tracker.record": {"expected_frequency": "per_trade", "idle_allowed": True},
    "regime_predictor.predict": {"expected_frequency": "continuous", "idle_allowed": False},
    "strategy_blender.blend": {"expected_frequency": "continuous", "idle_allowed": False},
    "strategy_allocator.allocate": {"expected_frequency": "continuous", "idle_allowed": False},
    # Execution — only when a routed order path runs
    "ExecutionRouter.execute": {"expected_frequency": "per_trade", "idle_allowed": True},
    "OrderManager.submit_order": {"expected_frequency": "per_trade", "idle_allowed": True},
    "ExecutionModel.execute_entry": {"expected_frequency": "per_trade", "idle_allowed": True},
    # Risk gates — conditional per symbol / bar
    "risk.can_open_position": {"expected_frequency": "conditional", "idle_allowed": True},
    "CooldownEngine.is_on_cooldown": {"expected_frequency": "conditional", "idle_allowed": True},
    "execution_gate.micro_structure_ok": {"expected_frequency": "conditional", "idle_allowed": True},
    # WebSocket
    "broadcast_loop": {"expected_frequency": "continuous", "idle_allowed": False},
    "broadcast_decisions_per_client": {"expected_frequency": "event", "idle_allowed": True},
}


def get_profile(name: str) -> FunctionProfile | None:
    return FUNCTION_PROFILES.get(name)
