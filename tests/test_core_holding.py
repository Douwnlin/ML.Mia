"""The core: 20% of the SIM account stays invested in the funds, trades come first, LIVE has none."""

import json

import pytest

import core.persistence as p
import pipeline.swing_runner as runner
from core import self_check, trial
from core.core_holding import decide_core, wanted_share
from core.markets import FUNDS
from tests.test_markets import mixed  # noqa: F401

RC = {"swing_core_share": 0.2, "swing_max_exposure": 0.95, "swing_crypto_risk": 0.12}
VOLS = {"SPY": 0.15, "GLD": 0.15, "SLV": 0.30}
OPEN = "2026-06-02 15:00"


def _shares(orders):
    return {o.symbol: round(o.share, 4) for o in orders}


def test_risk_is_spread_and_looked_at_once_a_month():
    seen = {}
    first = decide_core(RC, VOLS, {}, 0.3, 0.0, seen, "2026-06")
    assert _shares(first) == {"SPY": 0.08, "GLD": 0.08, "SLV": 0.04} and {o.kind for o in first} == {"BUY"}
    held = {"SPY": 0.12, "GLD": 0.07, "SLV": 0.02}
    assert not decide_core(RC, VOLS, held, 0.3, 0.0, seen, "2026-06")
    later = decide_core(RC, VOLS, held, 0.3, 0.0, seen, "2026-07")
    assert [(o.symbol, o.kind) for o in later] == [("SPY", "TRIM"), ("SLV", "BUY")]  # GLD is close enough


def test_trades_come_first():
    held = {"SPY": 0.1, "GLD": 0.1}
    out = decide_core(RC, VOLS, held, 0.75, 0.10, {}, "2026-06")
    assert all(o.kind == "TRIM" and o.now for o in out) and sum(o.share for o in out) == pytest.approx(0.11)
    out = decide_core(RC, VOLS, held, 0.90, 0.05, {}, "2026-06")
    assert all(o.kind == "EXIT" for o in out) and sum(o.share for o in out) == pytest.approx(0.2)
    assert all(o.kind == "EXIT" for o in decide_core({**RC, "swing_core_share": 0.0}, VOLS, held, 0.0, 0.0, {}, "2026-06"))


def test_coins_blocked_by_the_risk_limit_do_not_push_the_core_out():
    buys = [("BTC-USD", 0.15, 0.6), ("ETH-USD", 0.15, 0.6), ("SPY", 0.1, 0.15)]
    assert wanted_share(RC, buys, 0.12) == pytest.approx(0.1)
    assert wanted_share(RC, buys, 0.0) == pytest.approx(0.15 + 0.05 + 0.1)


def _quiet(monkeypatch):
    """No trades, so only the core acts."""
    from core.swing_engine import SwingDecision

    monkeypatch.setattr(runner, "decide_swing", lambda sig, rc, w: SwingDecision(sig.symbol, "WAIT", "test", bar_date=sig.bar_date))


def _set(**kw):
    p.update_runtime_config(lambda c: {**c, **kw})


def test_cycle_buys_the_core_once_and_keeps_it_out_of_the_statistics(mixed, monkeypatch):  # noqa: F811
    _quiet(monkeypatch)
    _set(swing_core_share=0.2)
    mixed("2026-06-02 03:00")
    assert not p.load_swing_book()["positions"]  # funds are closed
    for _ in range(3):
        mixed(OPEN)
    book = p.load_swing_book()["positions"]
    assert set(book) == {f"{s}#CORE" for s in FUNDS}
    assert sum(x["size_usd"] for x in book.values()) == pytest.approx(2000, rel=0.02)
    assert {x["strategy"] for x in book.values()} == {"SWING_CORE"} and all(x["take_profit"] is None for x in book.values())
    start = runner.pd.Timestamp("2026-06-01").timestamp()
    assert self_check.account_trades([], book, start) == []
    _set(swing_core_share=0.0)
    mixed("2026-06-02 15:05")
    s, trades = p.load_sim_state(), p.load_sim_trades(50)
    assert not p.load_swing_book()["positions"] and len(trades) == 5
    assert s["equity"] == pytest.approx(10000 + sum(t["pnl"] for t in trades), abs=0.05)
    rc = s["runtime_config"]
    assert rc["swing_stats"]["positions"] == 0 and rc["swing_reality_check"]["trades"] == 0 and trial.finished(trades, 0) == []


def test_core_grows_with_the_right_average_price(mixed, monkeypatch):  # noqa: F811
    _quiet(monkeypatch)
    _set(swing_core_share=0.1)
    mixed(OPEN)
    a = p.load_swing_book()["positions"]["SPY#CORE"]
    _set(swing_core_share=0.2, swing_core_month={})
    mixed("2026-06-02 15:10")
    b = p.load_swing_book()["positions"]["SPY#CORE"]
    assert b["quantity"] == pytest.approx(2 * a["quantity"], rel=0.02) and b["position_id"] == a["position_id"]
    assert b["quantity"] * b["entry"] == pytest.approx(b["size_usd"], rel=1e-6)


def test_paused_account_buys_no_core_but_catches_up_later(mixed, monkeypatch):  # noqa: F811
    _quiet(monkeypatch)
    _set(swing_core_share=0.2, trading_enabled=False)
    mixed(OPEN)
    assert not p.load_swing_book()["positions"]
    _set(trading_enabled=True)
    mixed("2026-06-02 15:10")
    assert len(p.load_swing_book()["positions"]) == 5


def test_trades_get_their_full_size_next_to_the_core(mixed, monkeypatch):  # noqa: F811
    """With and without a core, MIA's trades are the same size."""
    mixed(OPEN)
    plain = {k: v["size_usd"] for k, v in p.load_swing_book()["positions"].items()}
    p.reset_sim(10000, "BTC-USD", list(runner.load_sim_state()["symbols"]))
    p.save_sim_state(running=True)
    _set(swing_limit_orders=False, swing_crypto_risk=0.0, swing_core_share=0.2)
    mixed(OPEN)
    both = p.load_swing_book()["positions"]
    for k, size in plain.items():
        assert both[k]["size_usd"] == pytest.approx(size, rel=0.03), k
    assert any(k.endswith("#CORE") for k in both)


def test_deselected_fund_leaves_the_core(mixed, monkeypatch):  # noqa: F811
    _quiet(monkeypatch)
    _set(swing_core_share=0.2)
    mixed(OPEN)
    p.save_sim_state(symbols=["BTC-USD", "SPY", "GLD"])
    mixed("2026-06-02 15:10")
    assert set(p.load_swing_book()["positions"]) <= {"SPY#CORE", "GLD#CORE"}
    assert all(json.loads(t["features_json"])["exit_reason"] == "core" for t in p.load_sim_trades(50))
