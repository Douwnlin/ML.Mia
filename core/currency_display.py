"""
UI display currency: book amounts are USD for *-USD strategies; scale for GBP/EUR labels.

Persist `display_currency` and optional `display_fx_per_usd` (GBP per 1 USD) in runtime_config.
Override rate with env DISPLAY_FX_PER_USD when `display_fx_per_usd` is omitted.
"""

from __future__ import annotations

import os
import copy
from typing import Any

from core.utils.rounding import round2

_TRADE_MONEY_KEYS = frozenset({"pnl", "gross_pnl", "fees", "entry", "exit"})


def _scale_trade_rows(rows: list, fx: float) -> list:
    if fx == 1.0:
        return list(rows)
    scaled: list = []
    for t in rows:
        if not isinstance(t, dict):
            scaled.append(t)
            continue
        tt = dict(t)
        for k in _TRADE_MONEY_KEYS:
            if k in tt:
                tt[k] = scale_money(tt.get(k), fx)
        scaled.append(tt)
    return scaled


# Replit / UK default per product preference
DEFAULT_DISPLAY_CURRENCY = "GBP"

_FALLBACK_FX_PER_USD: dict[str, float] = {
    "USD": 1.0,
    "GBP": 0.79,
    "EUR": 0.92,
}


def currency_symbol(iso_code: str) -> str:
    c = str(iso_code or "USD").upper()
    if c == "GBP":
        return "£"
    if c == "EUR":
        return "€"
    if c == "USD":
        return "$"
    return c + " "


def normalize_display_currency(raw: str | None) -> str:
    c = str(raw or DEFAULT_DISPLAY_CURRENCY).strip().upper()
    if len(c) != 3:
        return DEFAULT_DISPLAY_CURRENCY
    return c


def resolve_display_fx_per_usd(rc: dict | None) -> tuple[str, float, str]:
    """
    Returns (display_currency, fx_per_usd, symbol).
    fx_per_usd: multiply USD book amounts to get display units.
    """
    rc = rc if isinstance(rc, dict) else {}
    code = normalize_display_currency(rc.get("display_currency"))
    explicit = rc.get("display_fx_per_usd")
    if explicit is not None:
        try:
            fx = float(explicit)
        except (TypeError, ValueError):
            fx = _FALLBACK_FX_PER_USD.get(code, 1.0)
        return code, max(1e-9, min(fx, 1e6)), currency_symbol(code)
    env = os.getenv("DISPLAY_FX_PER_USD", "").strip()
    if env:
        try:
            fx = float(env)
            return code, max(1e-9, min(fx, 1e6)), currency_symbol(code)
        except ValueError:
            pass
    fx = float(_FALLBACK_FX_PER_USD.get(code, 1.0))
    return code, fx, currency_symbol(code)


def scale_money(x: Any, fx: float) -> float:
    try:
        return round2(float(x) * float(fx))
    except (TypeError, ValueError):
        return 0.0


def capital_snapshot_for_display(snap: dict | None, fx: float) -> dict[str, Any]:
    if not isinstance(snap, dict):
        return {}
    if fx == 1.0:
        return dict(snap)
    keys = ("total_equity", "locked_capital", "available_balance", "gain_pot", "unrealized_pnl")
    out = dict(snap)
    for k in keys:
        if k in out:
            out[k] = scale_money(out[k], fx)
    return out


def open_position_for_display(pos: dict, fx: float) -> dict:
    if fx == 1.0:
        return dict(pos)
    out = dict(pos)
    for k in (
        "size_usd",
        "invested_amount",
        "current_value_usd",
        "unrealized_pnl",
        "entry",
        "entry_price",
        "mark_price",
    ):
        if k in out:
            out[k] = scale_money(out.get(k), fx)
    return out


def sim_portfolio_for_display(data: dict, rc: dict | None) -> dict:
    """Return portfolio dict with monetary fields scaled to display currency + metadata."""
    _, fx, sym = resolve_display_fx_per_usd(rc)
    if fx == 1.0:
        out = dict(data)
        code, _, _ = resolve_display_fx_per_usd(rc)
        out["display_currency"] = code
        out["display_currency_symbol"] = sym
        out["display_fx_per_usd"] = 1.0
        out["book_currency"] = "USD"
        return out
    out = copy.deepcopy(data)
    for k in (
        "pnl",
        "realized_pnl",
        "unrealized_pnl",
        "cash",
        "invested",
        "gain_pot",
    ):
        if k in out:
            out[k] = scale_money(out.get(k), fx)
    if "equity" in out and isinstance(out["equity"], list):
        out["equity"] = [scale_money(x, fx) for x in out["equity"]]
    op = out.get("open_positions")
    if isinstance(op, list):
        out["open_positions"] = [open_position_for_display(p, fx) if isinstance(p, dict) else p for p in op]
    if "trades" in out and isinstance(out["trades"], list):
        out["trades"] = _scale_trade_rows(out["trades"], fx)
    if "audit_trades" in out and isinstance(out["audit_trades"], list):
        scaled_audit = []
        for row in out["audit_trades"]:
            if not isinstance(row, dict):
                scaled_audit.append(row)
                continue
            r = dict(row)
            for k in ("value", "pnl", "entry_value"):
                if k in r:
                    r[k] = scale_money(r.get(k), fx)
            scaled_audit.append(r)
        out["audit_trades"] = scaled_audit
    code, _, _ = resolve_display_fx_per_usd(rc)
    out["display_currency"] = code
    out["display_currency_symbol"] = sym
    out["display_fx_per_usd"] = fx
    out["book_currency"] = "USD"
    return out


def account_money_fields_for_display(payload: dict, rc: dict | None) -> dict:
    """Scale top-level currency fields in account overview; leave ratios (drawdown) unchanged."""
    _, fx, sym = resolve_display_fx_per_usd(rc)
    if fx == 1.0:
        out = dict(payload)
        code, _, _ = resolve_display_fx_per_usd(rc)
        out["display_currency"] = code
        out["display_currency_symbol"] = sym
        out["display_fx_per_usd"] = 1.0
        out["book_currency"] = "USD"
        return out
    out = copy.deepcopy(payload)
    for k in ("total", "base", "pnl_total", "gains", "live_equity", "peak_equity", "last_lock_amount"):
        if k in out:
            out[k] = scale_money(out.get(k), fx)
    code, _, _ = resolve_display_fx_per_usd(rc)
    out["display_currency"] = code
    out["display_currency_symbol"] = sym
    out["display_fx_per_usd"] = fx
    out["book_currency"] = "USD"
    return out
