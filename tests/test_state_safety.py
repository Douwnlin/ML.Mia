"""Simultaneous writes, crashes and resets must never lose a trade or a setting."""

from __future__ import annotations

import json
import threading

import pandas as pd
import pytest

import core.persistence as p
import pipeline.swing_runner as runner
from core.config_runtime import clamp_runtime_config


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(p, "DB_PATH", tmp_path / "s.db")
    p.init_db()
    p.reset_sim(10000, "BTC-USD", ["BTC-USD"])
    runner.reset_caches()


def _trade(pnl):
    return {"timestamp": "2026-01-01T00:00:00+00:00", "symbol": "BTC-USD", "strategy": "SWING", "side": "long", "pnl": pnl}


def test_saving_one_field_keeps_the_others(db):
    p.save_sim_state(running=True, equity=12345.0, risk_warning="x")
    p.save_sim_state(running=False)
    s = p.load_sim_state()
    assert (s["running"], s["equity"], s["risk_warning"]) == (False, 12345.0, "x")


def test_parallel_deposits_trades_settings_and_stop(db):
    n = 25

    def deposits():
        for _ in range(n):
            p.save_sim_state(equity_delta=10.0, starting_capital_delta=10.0)

    def trades():
        for _ in range(n):
            p.commit_swing_book(p.load_swing_book()["epoch"], {}, {}, pnl=1.0, trade=_trade(1.0))

    def setting(name):
        def run():
            for i in range(n):
                p.update_runtime_config(lambda rc, i=i: {**rc, name: i})

        return run

    def stop():
        for _ in range(n):
            p.save_sim_state(running=False)

    threads = [threading.Thread(target=t) for t in (deposits, trades, setting("a"), setting("b"), stop)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    s = p.load_sim_state()
    assert s["equity"] == 10000 + n * 10 + n
    assert s["starting_capital"] == 10000 + n * 10
    assert (s["runtime_config"]["a"], s["runtime_config"]["b"]) == (n - 1, n - 1)
    assert len(p.load_sim_trades()) == n


def test_crash_during_a_fill_changes_nothing(db, monkeypatch):
    epoch = p.load_swing_book()["epoch"]
    p.commit_swing_book(epoch, {"BTC-USD": {"quantity": 1}}, {})

    def boom(*_a):
        raise RuntimeError("disk full")

    monkeypatch.setattr(p, "_insert_sim_audit_trade", boom)
    with pytest.raises(RuntimeError):
        p.commit_swing_book(epoch, {}, {}, pnl=50.0, trade=_trade(50.0), audit={"symbol": "BTC-USD"})
    assert p.load_swing_book()["positions"] == {"BTC-USD": {"quantity": 1}}
    assert p.load_sim_state()["equity"] == 10000 and p.load_sim_trades() == []


def test_reset_during_a_cycle_wins(db):
    epoch = p.load_swing_book()["epoch"]
    p.reset_sim(5000, "BTC-USD", ["BTC-USD"])
    with pytest.raises(p.SwingBookChanged):
        p.commit_swing_book(epoch, {"BTC-USD": {"quantity": 1}}, {}, pnl=99.0)
    assert p.load_swing_book()["positions"] == {} and p.load_sim_state()["equity"] == 5000


def test_settings_survive_clamping_with_unknown_keys(db):
    p.update_runtime_config(lambda rc: clamp_runtime_config({**rc, "swing_target_vol": 9, "mine": 1}))
    rc = p.load_sim_state()["runtime_config"]
    assert rc["swing_target_vol"] == 0.40 and rc["mine"] == 1


def test_impossible_prices_are_rejected():
    daily = pd.DataFrame({"close": [100.0]})
    ok = lambda px: runner._price_problem(pd.DataFrame({"close": [px]}), daily)  # noqa: E731
    assert ok(110.0) is None
    assert ok(0.0) and ok(float("nan")) and ok(1000.0) and ok(1.0)


def test_losing_dips_are_paused_then_retried():
    now = pd.Timestamp("2026-06-01").timestamp()

    def dip(pnl, days_ago):
        ts = pd.Timestamp(now - days_ago * 86400, unit="s", tz="UTC").isoformat()
        f = json.dumps({"full_position_close": True})
        return {"strategy": runner.DIP_STRATEGY, "timestamp": ts, "pnl": pnl, "duration_sec": 0, "features_json": f}

    losing = [dip(-10, i + 1) for i in range(8)]
    assert runner.dips_benched(losing, now)
    assert not runner.dips_benched(losing[:7], now)
    assert not runner.dips_benched([dip(100, 1), *losing[:7]], now)
    assert not runner.dips_benched(losing, now + 91 * 86400)


def test_failures_back_off_and_alert_once():
    sent = []
    alerts = type("A", (), {"alert": lambda self, *a: sent.append(a)})()
    runner._failures["count"] = 0
    waits = [runner.swing_backoff(False, alerts, "x") for _ in range(8)]
    assert waits == sorted(waits) and waits[-1] == 300 and len(sent) == 1
    assert runner.swing_backoff(True, alerts) == 0 and len(sent) == 2
