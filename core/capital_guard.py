"""
Pre-trade capital validation: hard limits for BUY/SELL before ExecutionRouter fills.

Capital model (sim / portfolio):
- total_equity_nav: equity + gain_pot + unrealized PnL on open positions (mark-to-market).
- locked_capital: USD still allocated to open positions (sum of remaining_size_usd).
- available_balance: max(0, total_equity_nav - locked_capital) — funds not tied up at cost basis.
- gain_pot: secured profit bucket (included in total_equity_nav for affordability).
"""

from __future__ import annotations

from typing import Any

_EPS = 1e-9


def locked_capital_usd(positions: dict[str, Any] | None) -> float:
    if not positions:
        return 0.0
    s = 0.0
    for p in positions.values():
        if not isinstance(p, dict):
            continue
        s += float(
            p.get("invested_amount", p.get("remaining_size_usd", p.get("size_usd", 0.0))) or 0.0
        )
    return max(0.0, s)


def unrealized_pnl_usd(positions: dict[str, Any] | None, price_by_symbol: dict[str, Any]) -> float:
    if not positions or not price_by_symbol:
        return 0.0
    total = 0.0
    for sym, pos in positions.items():
        if not isinstance(pos, dict):
            continue
        df = price_by_symbol.get(sym)
        if df is None or getattr(df, "empty", True):
            continue
        try:
            mark = float(df["close"].iloc[-1])
        except Exception:
            continue
        entry = float(pos.get("entry", 0.0) or 0.0)
        side = str(pos.get("side", "long"))
        size_usd = float(pos.get("remaining_size_usd", pos.get("size_usd", 0.0)) or 0.0)
        qty = pos.get("quantity")
        units = float(qty) if qty is not None else (size_usd / max(entry, 1e-12))
        if entry <= 0 or units <= 0:
            continue
        if side == "long":
            total += (mark - entry) * units
        else:
            total += (entry - mark) * units
    return float(total)


def capital_snapshot(
    equity: float,
    gain_pot: float,
    positions: dict[str, Any] | None,
    price_by_symbol: dict[str, Any] | None,
) -> dict[str, float]:
    """NAV-based snapshot for affordability checks."""
    locked = locked_capital_usd(positions)
    ur = unrealized_pnl_usd(positions, price_by_symbol or {})
    te = float(equity) + float(gain_pot) + float(ur)
    avail = float(te) - float(locked)
    return {
        "total_equity": float(te),
        "locked_capital": float(locked),
        "available_balance": max(0.0, avail),
        "gain_pot": float(gain_pot),
        "unrealized_pnl": float(ur),
    }


def buy_cost_usd(size_qty: float, price: float, fee_usd: float = 0.0) -> float:
    """Cash required for a BUY: notional + fees."""
    try:
        q = max(0.0, float(size_qty))
        p = max(0.0, float(price))
        f = max(0.0, float(fee_usd))
    except (TypeError, ValueError):
        return float("inf")
    return q * p + f


def can_execute_buy(
    cost: float,
    available_balance: float,
    *,
    min_buffer: float = 0.0,
    capital_safe_mode: bool = False,
) -> tuple[bool, str]:
    """
    Returns (allowed, reason). reason is empty when allowed.
    """
    if capital_safe_mode:
        return False, "CAPITAL_SAFE_MODE"
    try:
        c = float(cost)
        av = float(available_balance)
        buf = max(0.0, float(min_buffer))
    except (TypeError, ValueError):
        return False, "INVALID_INPUT"
    if c < -_EPS or av < -_EPS or buf < -_EPS:
        return False, "INVALID_INPUT"
    if c != c or av != av:  # NaN
        return False, "INVALID_INPUT"
    spendable = av - buf
    if spendable < -_EPS:
        return False, "BELOW_MIN_BUFFER"
    if c > spendable + _EPS:
        return False, "INSUFFICIENT_FUNDS"
    return True, ""


def can_execute_trade(
    position_size_qty: float,
    price: float,
    *,
    available_balance: float,
    fee_usd: float = 0.0,
    min_buffer: float = 0.0,
    capital_safe_mode: bool = False,
) -> tuple[bool, str]:
    """BUY-side check: cost <= available (minus buffer)."""
    cost = buy_cost_usd(position_size_qty, price, fee_usd)
    return can_execute_buy(
        cost,
        available_balance,
        min_buffer=min_buffer,
        capital_safe_mode=capital_safe_mode,
    )


def can_execute_sell_leg(*, has_open_position: bool) -> tuple[bool, str]:
    """Spot-style SELL only when an open position exists."""
    if has_open_position:
        return True, ""
    return False, "NO_OPEN_POSITION"


def clamp_notional_to_spendable(
    notional_usd: float,
    *,
    available_balance: float,
    fee_rate: float,
    min_buffer: float = 0.0,
) -> tuple[float, bool]:
    """
    Cap BUY notional so notional + fees <= available_balance - min_buffer.
    Fees modeled as notional * fee_rate. Returns (clamped_notional, was_clamped).
    """
    try:
        spendable = max(0.0, float(available_balance) - max(0.0, float(min_buffer)))
        r = max(0.0, float(fee_rate))
        n = max(0.0, float(notional_usd))
    except (TypeError, ValueError):
        return 0.0, True
    denom = 1.0 + r
    if denom <= 0.0:
        return 0.0, True
    cap = spendable / denom
    if n > cap + _EPS:
        return float(cap), True
    return float(n), False
