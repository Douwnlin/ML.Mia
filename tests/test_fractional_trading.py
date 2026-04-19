"""Fractional quantities, precision flooring, and capital identity checks."""

from __future__ import annotations

import pytest

from core.capital_guard import capital_snapshot, locked_capital_usd
from core.execution_router import ExecutionRouter
from core.precision import floor_quantity, normalize_order_quantity, rescale_fee_proportional


def test_case1_buy_notional_50_at_250_yields_quantity_0_2():
    """£100 balance context: buy £50 notional at price 250 → qty = 0.2"""
    capital = 50.0
    price = 250.0
    qty = capital / price
    assert qty == pytest.approx(0.2)
    assert floor_quantity("BTC-USD", qty) == pytest.approx(0.2)


def test_case2_partial_sell_reduces_quantity():
    """0.2 units: closing 25% of invested notional removes 25% of quantity → 0.15 left."""
    old_qty = 0.2
    rem = 50.0
    closed_usd = 12.5  # 25% of 50
    f = closed_usd / max(rem, 1e-12)
    new_qty = old_qty * (1.0 - f)
    assert new_qty == pytest.approx(0.15)


def test_case3_positions_plus_available_equals_equity():
    equity = 100.0
    gain_pot = 0.0
    price_data = {}
    positions = {
        "BTC-USD": {
            "entry": 250.0,
            "side": "long",
            "quantity": 0.2,
            "invested_amount": 50.0,
            "remaining_size_usd": 50.0,
            "size_usd": 50.0,
        }
    }
    snap = capital_snapshot(equity, gain_pot, positions, price_data)
    locked = locked_capital_usd(positions)
    assert locked == pytest.approx(50.0)
    assert snap["available_balance"] == pytest.approx(50.0)
    assert snap["total_equity"] == pytest.approx(100.0)
    assert locked + snap["available_balance"] == pytest.approx(snap["total_equity"])


def test_rescale_fee_when_qty_floored():
    raw_n = 100.0
    eff_n = 99.999
    f = rescale_fee_proportional(0.1, raw_n, eff_n)
    assert f < 0.1
    assert f == pytest.approx(0.1 * eff_n / raw_n)


def test_router_floors_buy_and_passes_capital():
    r = ExecutionRouter(mode="SIM")
    raw = 0.2000000004
    qn = normalize_order_quantity("BTC-USD", raw, side="buy")
    assert qn <= raw
    out = r.execute(
        "BTC-USD",
        "buy",
        raw,
        250.0,
        capital_context={
            "available_balance": 100.0,
            "fee_usd": 0.05,
            "min_buffer": 0.0,
            "capital_safe_mode": False,
        },
    )
    assert out.get("skipped") is not True
    assert float(out.get("size", 0.0)) == pytest.approx(qn)


def test_min_trade_quantity_skips_micro_order():
    r = ExecutionRouter(mode="SIM")
    out = r.execute(
        "BTC-USD",
        "buy",
        0.0001,
        50000.0,
        capital_context={
            "available_balance": 1e9,
            "fee_usd": 0.0,
            "min_buffer": 0.0,
            "capital_safe_mode": False,
            "min_trade_quantity": 0.001,
        },
    )
    assert out.get("skipped") is True
    assert out.get("reason") == "MIN_TRADE_SIZE"


def test_min_trade_full_liquidation_sell_exempt():
    """Selling entire normalized position is allowed below min (flatten remainder)."""
    r = ExecutionRouter(mode="SIM")
    out = r.execute(
        "BTC-USD",
        "sell",
        0.0001,
        50000.0,
        capital_context={
            "available_balance": 1e9,
            "has_open_position": True,
            "max_sell_quantity": 0.0001,
            "fee_usd": 0.0,
            "min_buffer": 0.0,
            "capital_safe_mode": False,
            "min_trade_quantity": 0.001,
        },
    )
    assert not out.get("skipped")
    assert str(out.get("status", "")).lower() == "filled"


def test_sell_respects_max_position_quantity():
    r = ExecutionRouter(mode="SIM")
    out = r.execute(
        "BTC-USD",
        "sell",
        0.5,
        100.0,
        capital_context={
            "available_balance": 1e6,
            "has_open_position": True,
            "max_sell_quantity": 0.2,
            "fee_usd": 0.0,
            "min_buffer": 0.0,
            "capital_safe_mode": False,
        },
    )
    assert not out.get("skipped")
    assert float(out.get("size", 0.0)) <= 0.2 + 1e-9
