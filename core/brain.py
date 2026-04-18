"""
Shared strategy brain: one decision surface for LIVE and SIM execution modes.

Full ML / ensemble logic lives in the existing pipeline (sim_runner, strategies, etc.).
This class is the canonical hook: plug richer `decide()` logic here or delegate to those modules.
"""

from __future__ import annotations

from typing import Any, Literal

from core.runtime_health import traced_method

Signal = Literal["buy", "sell", "hold"]


class Brain:
    """Market state in → trade signal out. Used by both live and paper execution paths."""

    @traced_method("Brain.decide")
    def decide(self, market_state: dict[str, Any]) -> Signal:
        trend = str(market_state.get("trend") or "").lower()
        if trend == "up":
            return "buy"
        if trend == "down":
            return "sell"
        return "hold"
