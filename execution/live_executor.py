"""
Live execution: real orders via exchange (Coinbase / ccxt).

Uses `ExecutionRouter` in LIVE mode. Requires API keys in env; never moves bank funds —
only exchange-side orders. Sandbox/paper should use `SimExecutor` or SANDBOX mode instead.
"""

from __future__ import annotations

from typing import Any

from core.execution_router import ExecutionRouter

Signal = str  # "buy" | "sell" | "hold"


class LiveExecutor:
    def __init__(self, exchange: Any = None, oms: Any = None) -> None:
        self._router = ExecutionRouter(mode="LIVE", exchange=exchange, oms=oms)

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
            return {"status": "skipped", "mode": "LIVE", "reason": "hold"}
        side = "buy" if s == "buy" else "sell"
        return self._router.execute(
            symbol, side, float(size), float(price), capital_context=capital_context
        )
