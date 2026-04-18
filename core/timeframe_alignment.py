"""
1m vs 5m trend alignment: boost when trends agree, WAIT when they conflict on directional trades.
"""

from __future__ import annotations

from typing import Any

from data.candles import load_ohlcv
from state.market_state import MarketStateEngine


def _sign(x: float) -> int:
    if x > 1e-6:
        return 1
    if x < -1e-6:
        return -1
    return 0


def dual_timeframe_alignment(
    symbol: str,
    df_1m,
    engine: MarketStateEngine,
) -> dict[str, Any]:
    """
    Compare trend_strength sign on latest 1m vs 5m bar.
    Returns multiplier and whether opposing trends force WAIT.
    """
    out: dict[str, Any] = {
        "aligned": False,
        "conflict": False,
        "multiplier": 1.0,
        "trend_1m": 0,
        "trend_5m": 0,
    }
    sym = symbol.replace("-", "/") if isinstance(symbol, str) and "-" in symbol else symbol
    try:
        df5 = load_ohlcv(symbol=sym, timeframe="5m", limit=120)
    except Exception:
        return out
    if df5 is None or len(df5) < 30:
        return out
    df5 = engine.compute(df5)
    d1 = df_1m.iloc[-1]
    d5 = df5.iloc[-1]
    t1 = float(d1.get("trend_strength", 0.0) or 0.0)
    t5 = float(d5.get("trend_strength", 0.0) or 0.0)
    s1 = _sign(t1)
    s5 = _sign(t5)
    out["trend_1m"] = s1
    out["trend_5m"] = s5
    if s1 == 0 or s5 == 0:
        out["multiplier"] = 0.9
        return out
    if s1 == s5:
        out["aligned"] = True
        out["multiplier"] = 1.3
        return out
    out["conflict"] = True
    out["multiplier"] = 0.7
    return out


def apply_alignment_to_ensemble(ensemble: dict, align: dict) -> dict:
    """Scale signal; on 1m vs 5m conflict attenuate — do not zero (that erased SELLs at inflections)."""
    e = dict(ensemble)
    mult = float(align.get("multiplier", 1.0))
    fs = float(e.get("final_signal", 0.0) or 0.0) * mult
    fs = max(-1.0, min(1.0, fs))
    if align.get("conflict"):
        fs = max(-1.0, min(1.0, fs * 0.5))
    e["final_signal"] = fs
    e["tf_alignment"] = {
        "aligned": bool(align.get("aligned")),
        "conflict": bool(align.get("conflict")),
        "multiplier": mult,
        "trend_1m": align.get("trend_1m"),
        "trend_5m": align.get("trend_5m"),
    }
    if align.get("conflict"):
        e["tf_alignment"]["forced_wait"] = False
    th = e.get("thresholds") or {}
    bt = float(th.get("buy_threshold", 0.18))
    st = float(th.get("sell_threshold", -0.14))
    fs2 = float(e.get("final_signal", 0.0) or 0.0)
    if fs2 > bt:
        e["action"] = "BUY"
    elif fs2 < st:
        e["action"] = "SELL"
    else:
        e["action"] = "WAIT"
    return e
