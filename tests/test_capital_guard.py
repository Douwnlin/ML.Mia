"""Capital guard: affordability, locked capital, ExecutionRouter hard stops."""

from __future__ import annotations

import pytest

from core.capital_guard import (
    buy_cost_usd,
    can_execute_buy,
    can_execute_trade,
    capital_snapshot,
    clamp_notional_to_spendable,
    locked_capital_usd,
)
from core.execution_router import ExecutionRouter


def test_buy_blocked_when_cost_exceeds_available():
    ok, reason = can_execute_buy(120.0, 100.0, min_buffer=0.0, capital_safe_mode=False)
    assert not ok
    assert reason == "INSUFFICIENT_FUNDS"


def test_buy_ok_when_within_balance():
    ok, reason = can_execute_buy(50.0, 100.0, min_buffer=0.0, capital_safe_mode=False)
    assert ok
    assert reason == ""


def test_clamp_notional_to_spendable():
    # spendable 100, fee 10% → max notional 100/1.1
    n, clipped = clamp_notional_to_spendable(200.0, available_balance=100.0, fee_rate=0.1, min_buffer=0.0)
    assert clipped is True
    assert n == pytest.approx(100.0 / 1.1)
    n2, clipped2 = clamp_notional_to_spendable(50.0, available_balance=100.0, fee_rate=0.1, min_buffer=0.0)
    assert clipped2 is False
    assert n2 == pytest.approx(50.0)


def test_can_execute_trade_helper():
    ok, _ = can_execute_trade(1.0, 50.0, available_balance=100.0, fee_usd=1.0, min_buffer=0.0)
    assert ok
    # 1*50 + 1 = 51 <= 100
    ok2, r2 = can_execute_trade(2.0, 50.0, available_balance=100.0, fee_usd=1.0, min_buffer=0.0)
    assert not ok2
    assert r2 == "INSUFFICIENT_FUNDS"


def test_min_buffer_blocks():
    ok, reason = can_execute_buy(1.0, 5.0, min_buffer=10.0, capital_safe_mode=False)
    assert not ok
    assert reason == "BELOW_MIN_BUFFER"


def test_capital_safe_mode_blocks_buy():
    ok, reason = can_execute_buy(1.0, 1e9, capital_safe_mode=True)
    assert not ok
    assert reason == "CAPITAL_SAFE_MODE"


def test_locked_capital_and_snapshot():
    positions = {
        "A": {"remaining_size_usd": 30.0, "entry": 1.0, "side": "long"},
        "B": {"remaining_size_usd": 20.0, "entry": 1.0, "side": "long"},
    }
    assert locked_capital_usd(positions) == pytest.approx(50.0)
    snap = capital_snapshot(100.0, 0.0, positions, {})
    assert snap["locked_capital"] == pytest.approx(50.0)
    assert snap["available_balance"] == pytest.approx(50.0)
    assert snap["total_equity"] == pytest.approx(100.0)


def test_multiple_positions_locked_never_exceeds_equity_without_unrealized():
    positions = {
        "A": {"remaining_size_usd": 40.0, "entry": 2.0, "side": "long"},
        "B": {"remaining_size_usd": 35.0, "entry": 3.0, "side": "long"},
    }
    equity = 100.0
    snap = capital_snapshot(equity, 0.0, positions, {})
    assert snap["locked_capital"] <= snap["total_equity"] + 1e-9
    assert snap["available_balance"] >= -1e-9


def test_execution_router_buy_requires_context():
    r = ExecutionRouter(mode="SIM")
    out = r.execute("BTC-USD", "buy", 1.0, 50.0)
    assert out.get("skipped") is True
    assert out.get("reason") == "MISSING_CAPITAL_CONTEXT"


def test_execution_router_buy_insufficient_funds():
    r = ExecutionRouter(mode="SIM")
    out = r.execute(
        "BTC-USD",
        "buy",
        1.0,
        50.0,
        capital_context={
            "available_balance": 10.0,
            "fee_usd": 0.0,
            "min_buffer": 0.0,
            "capital_safe_mode": False,
        },
    )
    assert out.get("skipped") is True
    assert out.get("reason") == "INSUFFICIENT_FUNDS"


def test_execution_router_buy_fills_when_affordable():
    r = ExecutionRouter(mode="SIM")
    cost = buy_cost_usd(1.0, 50.0, 0.0)
    out = r.execute(
        "BTC-USD",
        "buy",
        1.0,
        50.0,
        capital_context={
            "available_balance": cost + 1.0,
            "fee_usd": 0.0,
            "min_buffer": 0.0,
            "capital_safe_mode": False,
        },
    )
    assert str(out.get("status", "")).lower() == "filled"


def test_execution_router_sell_without_position_blocked():
    r = ExecutionRouter(mode="SIM")
    out = r.execute(
        "BTC-USD",
        "sell",
        1.0,
        50.0,
        capital_context={
            "available_balance": 1e6,
            "has_open_position": False,
            "fee_usd": 0.0,
            "min_buffer": 0.0,
            "capital_safe_mode": False,
        },
    )
    assert out.get("skipped") is True
    assert out.get("reason") == "NO_OPEN_POSITION"


def test_execution_router_sell_with_position_sim():
    r = ExecutionRouter(mode="SIM")
    out = r.execute(
        "BTC-USD",
        "sell",
        1.0,
        50.0,
        capital_context={
            "available_balance": 0.0,
            "has_open_position": True,
            "fee_usd": 0.0,
            "min_buffer": 0.0,
            "capital_safe_mode": False,
        },
    )
    assert str(out.get("status", "")).lower() == "filled"
