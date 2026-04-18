"""Money and size rounding — use before persist / API responses to avoid float drift."""

from __future__ import annotations


def round2(n: float | int | None) -> float:
    """Fiat / PnL / ledger fields (2 dp)."""
    if n is None:
        return 0.0
    try:
        return round(float(n) + 0.0, 2)
    except (TypeError, ValueError):
        return 0.0


def round6(n: float | int | None) -> float:
    """Crypto / position size (6 dp) — optional layer for execution precision."""
    if n is None:
        return 0.0
    try:
        return round(float(n) + 0.0, 6)
    except (TypeError, ValueError):
        return 0.0
