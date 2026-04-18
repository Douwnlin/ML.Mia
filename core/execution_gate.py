"""
1m-style execution helpers: micro-structure and chop as confidence multipliers (not hard blocks).
Does not place orders — used by sim_runner before entries.
"""

from __future__ import annotations

from typing import Any

from core.runtime_health import traced


def _f(x: Any, default: float = 0.0) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return default


def structure_confidence_adjustment(df, latest) -> tuple[float, str]:
    """
    Combined soft penalty multiplier in (0, 1], never a hard block.
    - Volume vs 20-bar mean < 1.05×: confidence ×0.7 (replaces old block at 1.1×).
    - Wide intrabar range: ×0.85 (was a block).
    - Chop (flat trend + low vol): ×0.85 (was a block).
    """
    mult = 1.0
    parts: list[str] = []
    if df is not None and len(df) >= 22:
        vol = _f(latest.get("volume", 0))
        vol_mean = _f(df["volume"].tail(20).mean(), 1e-12)
        ratio = vol / max(vol_mean, 1e-12)
        if ratio < 1.05:
            mult *= 0.7
            parts.append("volume_thin")
        hi = _f(latest.get("high"))
        lo = _f(latest.get("low"))
        cl = _f(latest.get("close"))
        if cl > 0:
            rng_pct = (hi - lo) / cl * 100.0
            if rng_pct > 0.2:
                mult *= 0.85
                parts.append("wide_bar")
    ts = _f(latest.get("trend_strength"))
    v = _f(latest.get("volatility"))
    if abs(ts) < 0.001 and v < 0.00012:
        mult *= 0.85
        parts.append("chop")
    return float(max(0.25, min(1.0, mult))), ",".join(parts)


@traced("execution_gate.micro_structure_ok")
def micro_structure_ok(df, latest) -> tuple[bool, str]:
    """Backward compat: never blocks; use structure_confidence_adjustment for penalties."""
    _, note = structure_confidence_adjustment(df, latest)
    return True, note


def no_trade_zone(latest) -> tuple[bool, str]:
    """Backward compat: chop handled in structure_confidence_adjustment."""
    return False, ""
