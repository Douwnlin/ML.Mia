"""
Simulation portfolio: internal balance / equity from persisted sim state.

UI deposits & withdrawals adjust the same ledger via FastAPI (`deposit` / `withdraw` on account).
"""

from __future__ import annotations

from typing import Any

from core.persistence import load_sim_state


class SimPortfolio:
    """Read-focused helper; the sim engine remains the source of truth in SQLite."""

    def snapshot(self) -> dict[str, Any]:
        return dict(load_sim_state() or {})

    def equity_with_price(self, mark_price: float) -> float:
        state = load_sim_state() or {}
        equity = float(state.get("equity", 0.0) or 0.0)
        gain_pot = float(state.get("gain_pot", 0.0) or 0.0)
        _ = mark_price  # reserved if we add per-symbol position MTM here
        return equity + gain_pot
