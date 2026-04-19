"""
Simulation execution: paper fills (no real exchange orders).

Delegates to `ExecutionRouter` in SIM mode. Portfolio state is persisted by the sim pipeline
(`core.persistence` / `sim_runner`), not inside this class.
"""

from __future__ import annotations

from typing import Any

from core.execution_router import ExecutionRouter

Signal = str


class SimExecutor:
    def __init__(self, exchange: Any = None, oms: Any = None) -> None:
        self._router = ExecutionRouter(mode="SIM", exchange=exchange, oms=oms)

    def execute(
        self,
        signal: Signal,
        symbol: str,
        size: float,
        price: float,
        *,
        capital_context: dict | None = None,
    ) -> dict[str, Any]:
        s = str(signal).lower()
        if s == "hold":
            return {"status": "skipped", "mode": "SIM", "reason": "hold"}
        side = "buy" if s == "buy" else "sell"
        return self._router.execute(
            symbol, side, float(size), float(price), capital_context=capital_context
        )
