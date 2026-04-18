"""
Live portfolio: view over exchange-linked equity (when connected).

Does not move bank money — internal accounting and exchange sync are layered separately.
"""

from __future__ import annotations

from typing import Any


class LivePortfolio:
    """Placeholder facade; wire to `ExecutionRouter.sync()` or metrics endpoints as needed."""

    def __init__(self, exchange: Any = None) -> None:
        self._exchange = exchange

    def snapshot(self) -> dict[str, Any]:
        return {
            "mode": "LIVE",
            "exchange_connected": self._exchange is not None,
            "note": "Use /portfolio and exchange sync for live metrics in this codebase.",
        }
