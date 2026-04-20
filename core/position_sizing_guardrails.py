"""
Hard portfolio / per-trade caps and linear system-stability scaling for position sizing.
"""

from __future__ import annotations

from typing import Any

from core.system_stability import get_weighted_stability_pct


def get_system_stability_score_01() -> float:
    """Weighted runtime health as [0, 1] (1 = healthy)."""
    try:
        s = float(get_weighted_stability_pct())
    except Exception:
        return 0.85
    return float(max(0.0, min(1.0, s / 100.0)))


def stability_sizing_note(stability_01: float, *, full_above: float = 0.8) -> str:
    if stability_01 >= full_above - 1e-9:
        return ""
    return "Reduced size due to system instability"


def merge_sizing_notes(*parts: str) -> str:
    xs = [str(p).strip() for p in parts if p and str(p).strip()]
    return "; ".join(xs)


def build_sizing_ui_snapshot(
    *,
    entry_quality_snap: dict[str, Any] | None,
    stability_01: float,
    equity: float,
    size_usd: float,
    quality_mult: float,
) -> dict[str, Any]:
    """Flatten fields for API/UI."""
    eq = dict(entry_quality_snap) if isinstance(entry_quality_snap, dict) else {}
    pct_pf = round(float(size_usd) / max(float(equity), 1e-12) * 100.0, 2)
    return {
        "system_stability_score": float(stability_01),
        "system_stability_pct": round(float(stability_01) * 100.0, 1),
        "quality_size_multiplier": float(quality_mult),
        "entry_quality_score": float(eq.get("entry_quality_score", 0.0) or 0.0),
        "entry_quality_pct": float(eq.get("entry_quality_pct", 0.0) or 0.0),
        "trade_grade": str(eq.get("trade_grade") or ""),
        "position_size_pct_portfolio": pct_pf,
        "sizing_summary_line": (
            f"Quality: {float(eq.get('entry_quality_pct', 0.0) or 0.0):.0f}% ({eq.get('trade_grade', '?')}) | "
            f"Stability: {float(stability_01) * 100.0:.0f}% | "
            f"Position Size: {pct_pf:.0f}%"
        ),
    }
