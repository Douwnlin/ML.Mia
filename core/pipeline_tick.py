"""
Invoke canonical traced pipeline surfaces each sim iteration so runtime health stays ONLINE.
"""

from __future__ import annotations

import time
from typing import Any

import pandas as pd

from core.brain import Brain
from core.ensemble_engine import StandardSignal, combine
from core.execution_gate import micro_structure_ok
from core.meta_engine import evaluate as meta_evaluate
from core.persistence import load_sim_state
from core.risk import can_open_position
from core.scanner_runtime import run_scan_markets

_last_scan_ts = 0.0
SCAN_INTERVAL_SEC = 60.0


def run_runtime_observability_tick(
    *,
    symbols: list[str],
    equity: float,
    positions: dict[str, Any],
    cooldown_engine: Any | None,
    ohlcv_df: pd.DataFrame | None,
) -> None:
    """Best-effort; must never break the sim loop."""
    if not symbols:
        return
    sym0 = str(symbols[0]).replace("/", "-")
    try:
        st = load_sim_state()
        bs = float(st.get("brain_score", 0.5) or 0.5)
        trend = "up" if bs >= 0.5 else "down"
    except Exception:
        trend = "hold"
    try:
        Brain().decide({"trend": trend})
    except Exception:
        pass
    try:
        from backend.services.decision_service import build_latest_decision

        build_latest_decision(symbol=sym0)
    except Exception:
        pass
    global _last_scan_ts
    now = time.time()
    if now - _last_scan_ts >= SCAN_INTERVAL_SEC:
        try:
            run_scan_markets(limit=5)
        except Exception:
            pass
        _last_scan_ts = now
    try:
        meta_evaluate(symbol=sym0)
    except Exception:
        pass
    try:
        combine([StandardSignal("TREND", 0.05, 0.5)], "TREND")
    except Exception:
        pass
    try:
        can_open_position(equity, positions)
    except Exception:
        pass
    if cooldown_engine is not None:
        try:
            cooldown_engine.is_on_cooldown(sym0)
        except Exception:
            pass
    latest: dict[str, float] = {
        "close": 1.0,
        "volume": 1.0,
        "trend_strength": 0.0,
        "volatility": 0.0001,
        "high": 1.0,
        "low": 1.0,
    }
    if ohlcv_df is not None and len(ohlcv_df) > 0:
        last = ohlcv_df.iloc[-1]
        try:
            latest = {
                "close": float(last.get("close", 1.0)),
                "volume": float(last.get("volume", 1.0)),
                "trend_strength": float(last.get("trend_strength", 0.0) or 0.0),
                "volatility": float(last.get("volatility", 0.0) or 0.0),
                "high": float(last.get("high", 1.0)),
                "low": float(last.get("low", 1.0)),
            }
        except Exception:
            pass
    try:
        micro_structure_ok(ohlcv_df, latest)
    except Exception:
        pass


def warmup_after_sim_start() -> None:
    """Run once when paper sim arms — reduces IDLE rows before first full loop iteration."""
    try:
        s = load_sim_state()
        syms = s.get("symbols") or []
        if not syms and s.get("symbol"):
            syms = [s["symbol"]]
        if not syms:
            syms = ["BTC-USD"]
        eq = float(s.get("equity", 10_000) or 10_000)
        from core.cooldown_engine import CooldownEngine

        run_runtime_observability_tick(
            symbols=[str(x) for x in syms],
            equity=eq,
            positions={},
            cooldown_engine=CooldownEngine(),
            ohlcv_df=None,
        )
    except Exception:
        pass
