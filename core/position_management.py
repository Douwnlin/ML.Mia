"""
Professional trade management helpers (sim / long-first): risk caps, stops, trailing, partial exits.

Position state is stored as dicts on `positions[symbol]` in `sim_runner` — see keys in `attach_position_metadata`.
"""

from __future__ import annotations

import uuid
from typing import Any

from core.utils.rounding import round2


def new_position_id() -> str:
    return str(uuid.uuid4())


def cap_size_usd_by_risk_long(
    equity: float,
    size_usd: float,
    *,
    risk_pct: float,
    stop_distance_pct: float,
) -> float:
    """
    Cap notional so worst-case loss to stop (~ stop_distance_pct of notional) <= equity * risk_pct.
    Long with stop below entry: max_loss ≈ notional * stop_distance_pct.
    """
    if equity <= 0 or risk_pct <= 0 or stop_distance_pct <= 0:
        return round2(float(size_usd))
    risk_budget = float(equity) * float(risk_pct)
    max_notional = risk_budget / max(float(stop_distance_pct), 1e-12)
    return round2(min(float(size_usd), max_notional))


def initial_stop_loss_long(entry: float, stop_loss_pct: float) -> float:
    return round2(float(entry) * (1.0 - max(float(stop_loss_pct), 1e-6)))


def initial_take_profit_long(entry: float, take_profit_pct: float | None) -> float | None:
    if take_profit_pct is None or float(take_profit_pct) <= 0:
        return None
    return round2(float(entry) * (1.0 + float(take_profit_pct)))


def update_price_excursion(pos: dict[str, Any], mark_price: float) -> dict[str, Any]:
    """Track running max/min price after entry for MFE/MAE logging (long and short)."""
    out = dict(pos)
    entry = float(out.get("entry", 0.0) or 0.0)
    mp = float(mark_price)
    if entry <= 0:
        return out
    side = str(out.get("side", "long")).lower()
    if side == "long":
        hi = float(out.get("excursion_high", entry) or entry)
        lo = float(out.get("excursion_low", entry) or entry)
        out["excursion_high"] = round2(max(hi, mp))
        out["excursion_low"] = round2(min(lo, mp))
    else:
        hi = float(out.get("excursion_high", entry) or entry)
        lo = float(out.get("excursion_low", entry) or entry)
        out["excursion_high"] = round2(max(hi, mp))
        out["excursion_low"] = round2(min(lo, mp))
    return out


def excursion_metrics_at_close(*, pos: dict[str, Any], exit_price: float, side: str) -> dict[str, float]:
    """MFE/MAE as positive fractions of entry; includes exit tick in min/max."""
    entry = float(pos.get("entry", 0.0) or 0.0)
    ex = float(exit_price)
    hi = float(pos.get("excursion_high", entry) or entry)
    lo = float(pos.get("excursion_low", entry) or entry)
    sd = str(side).lower()
    if sd == "long":
        hi = max(hi, ex)
        lo = min(lo, ex)
        mfe_pct = (hi - entry) / max(entry, 1e-12)
        mae_pct = (entry - lo) / max(entry, 1e-12)
    else:
        hi = max(hi, ex)
        lo = min(lo, ex)
        mfe_pct = (entry - lo) / max(entry, 1e-12)
        mae_pct = (hi - entry) / max(entry, 1e-12)
    return {
        "max_price_after_entry": hi,
        "min_price_after_entry": lo,
        "mfe_pct": max(0.0, float(mfe_pct)),
        "mae_pct": max(0.0, float(mae_pct)),
    }


def update_trailing_stop_long(pos: dict[str, Any], mark_price: float, trail_pct: float) -> dict[str, Any]:
    """Raise `highest_price` and set `trailing_stop` below the swing high (long)."""
    out = dict(pos)
    entry = float(out.get("entry", 0.0) or 0.0)
    hi = float(out.get("highest_price") or entry or mark_price)
    hi = max(hi, float(mark_price))
    out["highest_price"] = round2(hi)
    tp = max(float(trail_pct), 1e-6)
    out["trailing_stop"] = round2(hi * (1.0 - tp))
    return out


def exit_reason_long(
    mark_price: float,
    *,
    stop_loss: float | None,
    take_profit: float | None,
    trailing_stop: float | None,
) -> str | None:
    """Return exit reason or None. Order: stop_loss, take_profit, trailing_stop."""
    mp = float(mark_price)
    if stop_loss is not None and mp <= float(stop_loss):
        return "stop_loss"
    if take_profit is not None and mp >= float(take_profit):
        return "take_profit"
    if trailing_stop is not None and mp <= float(trailing_stop):
        return "trailing_stop"
    return None


def remaining_size_usd(pos: dict[str, Any]) -> float:
    if pos.get("invested_amount") is not None:
        return float(pos.get("invested_amount") or 0.0)
    return float(pos.get("remaining_size_usd", pos.get("size_usd", 0.0)) or 0.0)


def compute_long_exit_pnls(
    *,
    entry: float,
    exit_price: float,
    size_usd_closed: float,
    entry_fee_slice: float,
    exit_fee: float,
    side: str,
) -> tuple[float, float]:
    """Gross PnL and net PnL for the closed notional slice."""
    units = float(size_usd_closed) / max(float(entry), 1e-12)
    if str(side).lower() == "long":
        gross = (float(exit_price) - float(entry)) * units
    else:
        gross = (float(entry) - float(exit_price)) * units
    pnl = gross - float(entry_fee_slice) - float(exit_fee)
    return round2(gross), round2(pnl)


def partial_close_fraction(raw: float) -> float:
    x = float(raw)
    if x <= 0 or x > 1.0:
        return 1.0
    return x
