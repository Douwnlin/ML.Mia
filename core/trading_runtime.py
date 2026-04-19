"""
Single runtime: shared `Brain` + mode-specific executor (LIVE vs SIM).

Existing long-running loops (`pipeline.sim_runner`, etc.) can adopt this shape incrementally
without a big-bang refactor.
"""

from __future__ import annotations

from typing import Any, Literal

from core.brain import Brain
from execution.live_executor import LiveExecutor
from execution.sim_executor import SimExecutor

Mode = Literal["LIVE", "SIM"]


class TradingRuntime:
    def __init__(
        self,
        mode: Mode | str,
        *,
        exchange: Any = None,
        oms: Any = None,
        brain: Brain | None = None,
    ) -> None:
        self.mode = str(mode).upper()
        self.brain = brain or Brain()
        if self.mode == "LIVE":
            self.executor: LiveExecutor | SimExecutor = LiveExecutor(exchange=exchange, oms=oms)
        else:
            self.executor = SimExecutor(exchange=exchange, oms=oms)

    def step(
        self,
        market_state: dict[str, Any],
        *,
        symbol: str,
        price: float,
        size: float,
        capital_context: dict | None = None,
    ) -> dict[str, Any]:
        signal = self.brain.decide(market_state)
        return self.executor.execute(
            signal, symbol, float(size), float(price), capital_context=capital_context
        )
