"""
Post-sell re-entry gate: dip + multi-TF bounce confidence + alignment.
Replaces time-based per-symbol cooldown when `reentry_gating_enabled` is True.
"""

from __future__ import annotations

import math
import time
from typing import Any

import pandas as pd

from core.multi_tf_features import MultiTFFeatures, _rsi_14

STATE_NORMAL = "NORMAL"
STATE_WAIT = "WAIT_FOR_REENTRY"


def load_reentry_states(rc: dict | None) -> dict[str, dict[str, Any]]:
    raw = (rc or {}).get("post_sell_reentry_states")
    if not isinstance(raw, dict):
        return {}
    out: dict[str, dict[str, Any]] = {}
    for k, v in raw.items():
        if isinstance(v, dict):
            out[str(k)] = dict(v)
    return out


def persist_reentry_states(rc: dict, states: dict[str, dict[str, Any]]) -> None:
    rc["post_sell_reentry_states"] = {str(k): dict(v) for k, v in states.items()}


def mark_wait_after_sell(states: dict[str, dict[str, Any]], symbol: str, sell_price: float) -> None:
    sym = str(symbol)
    px = float(sell_price)
    now = time.time()
    states[sym] = {
        "state": STATE_WAIT,
        "last_sell_price": px,
        "last_sell_unix": now,
        "lowest_since_sell": px,
    }


def tick_low(states: dict[str, dict[str, Any]], symbol: str, price: float) -> None:
    sym = str(symbol)
    rec = states.get(sym)
    if not rec or rec.get("state") != STATE_WAIT:
        return
    p = float(price)
    prev = float(rec.get("lowest_since_sell", p))
    rec["lowest_since_sell"] = min(prev, p)


def reset_after_buy(states: dict[str, dict[str, Any]], symbol: str) -> None:
    states.pop(str(symbol), None)


def _dynamic_dip_threshold(
    *,
    base: float,
    vol_1m: float,
    vol_mult: float,
    cap: float = 0.06,
) -> float:
    b = max(0.003, float(base))
    v = max(0.0, float(vol_1m))
    t = b + float(vol_mult) * v
    return float(min(t, cap))


def _strong_downtrend_15m(feats: MultiTFFeatures | None, threshold: float) -> bool:
    if feats is None:
        return False
    return float(feats.tf15m.trend_strength) < float(threshold)


def alignment_up(feats: MultiTFFeatures | None, eps: float = 1e-9) -> bool:
    if feats is None:
        return False
    return float(feats.tf1m.trend_strength) > eps and float(feats.tf5m.trend_strength) > eps


def _higher_low_5m(df: pd.DataFrame | None) -> bool:
    if df is None or len(df) < 12:
        return False
    low = df["low"].astype(float)
    a = float(low.tail(3).min())
    b = float(low.iloc[-6:-3].min())
    return a > b * (1.0 + 1e-9)


def _rsi_rising_from_oversold(df: pd.DataFrame | None) -> float:
    """Score 0..1: RSI recovering from oversold."""
    if df is None or len(df) < 20:
        return 0.0
    close = df["close"].astype(float)
    rsi_now = _rsi_14(close)
    rsi_prev = _rsi_14(close.iloc[:-3])
    if rsi_now < 30:
        return 0.0
    if rsi_prev < 38 and rsi_now > rsi_prev + 2.0:
        return min(1.0, (rsi_now - rsi_prev) / 25.0 + 0.35)
    if rsi_now > 40 and rsi_now > rsi_prev:
        return 0.25
    return 0.1 if rsi_now > rsi_prev else 0.0


def _vol_compression_expansion(df: pd.DataFrame | None) -> float:
    if df is None or len(df) < 35:
        return 0.0
    c = df["close"].astype(float).tail(30).to_numpy()
    s5 = float(c[-5:].std() or 0.0)
    s20 = float(c[:-5].std() or 0.0)
    if s20 <= 1e-12:
        return 0.0
    ratio = s5 / s20
    if ratio < 0.65:
        return 0.2
    if ratio > 1.15:
        return 0.35
    return 0.1


def compute_bounce_confidence(
    feats: MultiTFFeatures | None,
    raw: dict[str, pd.DataFrame] | None,
) -> float:
    """
    Heuristic bounce probability in [0, 1] from 1m / 5m / 15m features + OHLCV.
    """
    if feats is None:
        return 0.0
    df1 = raw.get("1m") if isinstance(raw, dict) else None
    df5 = raw.get("5m") if isinstance(raw, dict) else None
    parts: list[float] = []

    m1, m5, m15 = feats.tf1m, feats.tf5m, feats.tf15m
    # 1m momentum flip / up
    if float(m1.momentum) > 0:
        parts.append(0.22 + min(0.13, float(m1.momentum) * 4.0))
    elif float(m1.momentum) > -0.001:
        parts.append(0.08)
    else:
        parts.append(0.0)

    # 1m acceleration (last 3 bars)
    if df1 is not None and len(df1) >= 5:
        cl = df1["close"].astype(float)
        c0, c3 = float(cl.iloc[-1]), float(cl.iloc[-4])
        acc = (c0 - c3) / max(abs(c3), 1e-12)
        if acc > 0:
            parts.append(min(0.18, acc * 3.0))
        else:
            parts.append(0.0)
    else:
        parts.append(0.0)

    # 5m stabilizing / reversing
    if float(m5.trend_strength) > -0.0008:
        parts.append(0.12 + min(0.1, max(0.0, float(m5.trend_strength)) * 20.0))
    else:
        parts.append(0.02)
    if _higher_low_5m(df5):
        parts.append(0.14)

    # 15m context: not crashing
    if float(m15.trend_strength) > -0.002:
        parts.append(0.12)
    elif float(m15.trend_strength) > -0.004:
        parts.append(0.05)
    else:
        parts.append(0.0)

    parts.append(_rsi_rising_from_oversold(df1) * 0.9)
    if float(m1.volume_spike) > 1.15:
        parts.append(min(0.12, (float(m1.volume_spike) - 1.0) * 0.25))
    parts.append(_vol_compression_expansion(df1))

    s = sum(parts)
    if not math.isfinite(s):
        return 0.0
    return float(max(0.0, min(1.0, s)))


def chop_no_trade_zone(
    raw: dict[str, pd.DataFrame] | None,
    *,
    range_ratio_max: float,
) -> tuple[bool, str]:
    """Tight 15m range vs price ≈ chop / no-trade."""
    df15 = raw.get("15m") if isinstance(raw, dict) else None
    if df15 is None or len(df15) < 20:
        return False, ""
    c = df15["close"].astype(float).tail(20)
    hi, lo, last = float(c.max()), float(c.min()), float(c.iloc[-1])
    if last <= 1e-12:
        return False, ""
    rng = (hi - lo) / last
    if rng < float(range_ratio_max):
        return True, "chop / tight range"
    return False, ""


def evaluate_reentry(
    *,
    states: dict[str, dict[str, Any]],
    symbol: str,
    price: float,
    feats: MultiTFFeatures | None,
    raw: dict[str, pd.DataFrame] | None,
    runtime_config: dict[str, Any],
) -> dict[str, Any]:
    """
    Full gate for a new LONG entry when flat. If not waiting, allow_entry True.
    """
    sym = str(symbol)
    rec = states.get(sym)
    if not rec or rec.get("state") != STATE_WAIT:
        return {
            "state": STATE_NORMAL,
            "allow_entry": True,
            "reason": "",
            "dip_strength": 0.0,
            "dip_strength_pct": 0.0,
            "dip_detected": False,
            "dip_threshold": 0.0,
            "bounce_confidence": 1.0,
            "alignment_up": True,
            "strong_downtrend_15m": False,
        }

    last_sell = float(rec.get("last_sell_price", 0.0) or 0.0)
    low_since = float(rec.get("lowest_since_sell", price) or price)
    tick_low(states, sym, float(price))

    base = float(runtime_config.get("reentry_dip_base_threshold", 0.015))
    vol_mult = float(runtime_config.get("reentry_vol_threshold_multiplier", 0.5))
    vol1 = float(feats.tf1m.volatility) if feats is not None else 0.0
    dip_cap = float(runtime_config.get("reentry_vol_threshold_cap", 0.04))
    dip_thr = _dynamic_dip_threshold(base=base, vol_1m=vol1, vol_mult=vol_mult, cap=dip_cap)

    if last_sell <= 1e-12:
        return {
            "state": STATE_WAIT,
            "allow_entry": False,
            "reason": "Waiting: invalid reference price",
            "dip_strength": 0.0,
            "dip_strength_pct": 0.0,
            "dip_detected": False,
            "dip_threshold": dip_thr,
            "bounce_confidence": 0.0,
            "alignment_up": False,
            "strong_downtrend_15m": False,
        }

    # Dip vs sell price (recovery entries after meaningful pullback)
    dip_strength = (last_sell - float(price)) / last_sell
    dip_from_low = (last_sell - low_since) / last_sell if last_sell > 0 else 0.0
    dip_detected = dip_strength >= dip_thr or dip_from_low >= dip_thr

    bounce = compute_bounce_confidence(feats, raw)
    b_thr = float(runtime_config.get("reentry_bounce_confidence_threshold", 0.72))
    dd_thr = float(runtime_config.get("reentry_downtrend_15m_threshold", -0.35))
    strong_down = _strong_downtrend_15m(feats, dd_thr)
    aligned = alignment_up(feats)

    chop_on = bool(runtime_config.get("reentry_chop_block_enabled", True))
    chop, chop_reason = (
        chop_no_trade_zone(
            raw,
            range_ratio_max=float(runtime_config.get("reentry_chop_range_ratio_max", 0.0045)),
        )
        if chop_on
        else (False, "")
    )

    reason = ""
    allow = True
    if not dip_detected:
        allow = False
        reason = "Waiting: no dip"
    elif strong_down:
        allow = False
        reason = "Waiting: downtrend detected"
    elif bounce < b_thr:
        allow = False
        reason = "Waiting: low bounce confidence"
    elif not aligned:
        allow = False
        reason = "Waiting: MTF not aligned"
    elif chop:
        allow = False
        reason = f"Waiting: {chop_reason}"

    return {
        "state": STATE_WAIT,
        "allow_entry": allow,
        "reason": reason,
        "dip_strength": float(dip_strength),
        "dip_strength_pct": float(dip_strength * 100.0),
        "dip_detected": dip_detected,
        "dip_threshold": float(dip_thr),
        "bounce_confidence": float(bounce),
        "bounce_threshold": float(b_thr),
        "alignment_up": aligned,
        "strong_downtrend_15m": strong_down,
        "lowest_since_sell": float(low_since),
        "last_sell_price": float(last_sell),
    }
