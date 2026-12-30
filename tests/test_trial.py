"""SIM trial, weekly self-check, phone messages, first LIVE limit."""

import json

import numpy as np
import pandas as pd
import pytest
from fastapi import HTTPException

import core.persistence as p
from core import phone, self_check, trial
from core.swing_training import luck_range
from desktop import live_account
from tests.test_swing_engine import paper  # noqa: F401

SETTINGS, SEND = phone._settings, phone.send
DAY = 86400.0
T0 = pd.Timestamp("2026-01-01").timestamp()


def _trade(day, pnl=5.0, symbol="BTC-USD", fees=2.0):
    at = pd.Timestamp(T0 + day * DAY, unit="s").isoformat()
    f = {"full_position_close": True, "closed_notional_usd": 400.0}
    return {"timestamp": at, "symbol": symbol, "strategy": "SWING", "pnl": pnl, "fees": fees, "gross_pnl": pnl + fees, "features_json": json.dumps(f)}


def _run(days, skip=()):
    t = None
    for d in range(days + 1):
        if d not in skip:
            t = trial.follow(t, "steady", ["BTC-USD", "SPY"], 10000.0, T0 + d * DAY)
    return t


GOOD = {"trial": T0, "agree": 0.95, "apart": 0.01}


def test_trial_passes_only_when_everything_is_met():
    t, trades, now = _run(90), [_trade(2 * i + 1) for i in range(30)], T0 + 90 * DAY
    assert trial.verdict(t, trades, GOOD, now)["status"] == "passed"
    assert trial.verdict(_run(89), trades, GOOD, T0 + 89 * DAY)["status"] == "running"
    assert trial.verdict(t, trades[:29], GOOD, now)["status"] == "running"
    assert trial.verdict(t, trades, None, now)["status"] == "failed"
    assert trial.verdict(t, trades, {**GOOD, "agree": 0.8}, now)["status"] == "failed"
    assert trial.verdict(t, trades, {**GOOD, "apart": -0.05}, now)["status"] == "failed"
    assert trial.verdict(t, trades, {**GOOD, "trial": 1.0}, now)["status"] == "failed"  # a check of an older trial
    assert trial.verdict(t, [_trade(i, fees=9.0) for i in range(30)], GOOD, now)["status"] == "failed"
    assert trial.verdict(_run(90, skip=range(10, 20)), trades, GOOD, now)["status"] == "failed"
    trial.note(t, "Loss limit reached")
    assert trial.verdict(t, trades, GOOD, now)["status"] == "failed"


def test_old_trades_do_not_count_and_a_change_starts_again():
    t = _run(5)
    assert len(trial.finished([_trade(-3), _trade(1)], T0)) == 1
    again = trial.follow(t, "trend", ["BTC-USD", "SPY"], 9000.0, T0 + 6 * DAY)
    assert again["started"] == T0 + 6 * DAY and again["days_awake"] == 1
    assert trial.follow(t, "steady", ["SPY", "BTC-USD"], 1.0, T0 + 6 * DAY)["started"] == T0


def test_cycle_keeps_the_trial(paper):  # noqa: F811
    paper[0]()
    first = p.load_sim_state()["runtime_config"]["trial"]
    paper[0]()
    s = p.load_sim_state()["runtime_config"]
    assert s["trial"]["started"] == first["started"] and s["trial_result"]["status"] == "running"
    p.reset_sim(500, "BTC-USD", ["BTC-USD"])
    assert not p.load_sim_state()["runtime_config"].get("trial")


def test_compare_matches_each_trade_once():
    d = pd.Timestamp
    a = [("BTC-USD", "trend", d("2026-01-05")), ("BTC-USD", "trend", d("2026-02-05")), ("SPY", "trend", d("2026-01-09"))]
    b = [("BTC-USD", "trend", d("2026-01-06")), ("BTC-USD", "dip", d("2026-02-05")), ("SPY", "trend", d("2026-01-09"))]
    r = self_check.compare(a, b)
    assert r["both"] == 2 and r["agree"] == 0.5 and r["only_sim"] == ["BTC-USD trend 2026-02-05"] and len(r["only_replay"]) == 1
    assert self_check.compare(a[:1], b[:1])["agree"] is None


def test_self_check_against_the_real_replay():
    from core.swing_training import backtest
    from tests.test_learning import _panel

    panel = _panel()
    start = pd.Timestamp("2024-06-10 09:00").timestamp()
    rc = {"trial": {"started": start, "markets": list(panel), "nav": 100.0}, "swing_nav": 100.0, "swing_profile": "steady"}
    r = backtest(panel, "2024-06-09", str(panel["BTC-USD"].index[-1].date()), rc, examined=True)
    rows = [
        {"timestamp": t["opened"].isoformat(), "symbol": t["symbol"], "strategy": "SWING" if t["kind"] == "trend" else "SWING_DIP", "features_json": '{"full_position_close": true}'}
        for t in r["trades"]
    ]
    held = {s: {"symbol": s, "strategy": "SWING" if k == "trend" else "SWING_DIP", "timestamp": d.isoformat()} for s, k, d in r["open_positions"]}
    out = self_check.check(panel, {"runtime_config": rc}, rows, held)
    assert out["agree"] == 1.0 and out["both"] >= 3 and out["apart"] == pytest.approx(-r["total_return"])
    assert self_check.check(panel, {"runtime_config": rc}, rows[: len(rows) // 2], {})["agree"] < 0.9


def test_luck_range():
    idx = pd.date_range("2020-01-01", periods=1500)
    c = pd.Series(np.cumprod(1 + np.random.default_rng(1).normal(0.0004, 0.01, 1500)), idx)
    r = luck_range(c)
    assert r["bad"] < r["middle"] < r["good"] and 0 < r["losing"] < 1 and luck_range(c[:400]) is None


def test_phone_is_off_by_default_and_never_repeats(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(phone, "_settings", SETTINGS)
    sent = []
    monkeypatch.setattr(phone, "_quietly", lambda *a, **k: sent.append((a, k)))
    monkeypatch.setattr(phone, "_told", {})
    monkeypatch.setattr(phone, "_moved", 0.0)
    phone.tell("loss", "x", 1e9)
    phone.offline_soon(now=1e9)
    assert not sent and phone.channel() is None
    name = phone.switch(True)["channel"]
    assert len(name) >= 19 and phone.switch(True)["channel"] == name
    for dt in (0, 60, 2 * DAY):
        phone.tell("loss", "x", 1e9 + dt)
    assert len(sent) == 2
    phone.offline_soon(now=1e9)
    phone.offline_soon(now=1e9 + 60)
    phone.offline_soon(now=1e9 + 3700)
    assert len(sent) == 4 and sent[-1][1]["later"] == "26h"
    live = tmp_path / "live"
    live.mkdir()
    monkeypatch.chdir(live)
    assert phone.channel() == name and phone._account() == "live"


def test_phone_request_format(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(phone, "_settings", lambda: {"on": True, "channel": "mia-a"})
    got = []

    class Answer:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(phone.urllib.request, "urlopen", lambda r, timeout: got.append(r) or Answer())
    SEND("T", "später", slot="offline-sim", later="26h")
    SEND("", "", slot="offline-sim", cancel=True)
    assert got[0].full_url == "https://ntfy.sh/mia-a/offline-sim" and got[0].get_header("In") == "26h" and got[0].data == "später".encode()
    assert got[1].get_method() == "DELETE"


def test_live_limit_grows_in_steps(tmp_path, monkeypatch):
    (tmp_path / "live").mkdir()
    (tmp_path / "runtime").mkdir()
    monkeypatch.chdir(tmp_path / "live")
    live_account._allow(200)
    with pytest.raises(HTTPException):
        live_account._allow(201)
    for status, rules, free in (("running", trial.RULES, False), ("passed", "old", False), ("passed", trial.RULES, True)):
        (tmp_path / "runtime/trial.json").write_text(json.dumps({"status": status, "rules": rules}))
        assert (live_account.highest_limit() is None) == free
