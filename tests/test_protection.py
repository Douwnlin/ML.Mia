"""Phase 1: 10-trade check, crypto risk limit, paper loss limit, backups."""


import pandas as pd
import pytest

import core.persistence as p
import pipeline.swing_runner as runner
from core import backup
from core.config_runtime import default_runtime_config
from core.reality_check import reality_check
from core.swing_engine import crypto_room
from tests.test_swing_engine import _book, paper  # noqa: F401

REAL_TICK = backup.tick


def test_check_waits_for_ten_trades_and_ignores_the_ones_in_between():
    assert reality_check([-0.5] * 9, "steady", False)["status"] == "collecting"
    bad = [-0.08] * 10
    assert reality_check(bad, "steady", False)["status"] == "below"
    assert reality_check([0.5] * 9 + bad, "steady", False)["status"] == "below"  # judged again only at 20
    assert reality_check([0.5] * 10 + bad, "steady", False)["status"] == "normal"


def test_ordinary_losing_run_is_normal_and_slow_bleeding_is_not():
    assert reality_check([-0.03] * 10, "steady", False)["status"] == "normal"
    assert reality_check([-0.05] * 10, "steady", False)["status"] == "normal"
    assert reality_check([-0.05] * 20, "steady", False)["status"] == "below"
    assert reality_check([-0.09] * 10, "trend", True)["status"] == "normal"


def test_coins_share_one_risk_limit():
    rc = {**default_runtime_config(), "swing_crypto_risk": 0.12}
    assert crypto_room(rc, 0.0, 0.6) == pytest.approx(0.2)
    assert crypto_room(rc, 0.09, 0.6) == pytest.approx(0.05)
    assert crypto_room(rc, 0.2, 0.6) == 0.0


def _rc(**kw):
    p.update_runtime_config(lambda c: {**c, **kw})


def test_cycle_respects_the_crypto_limit(paper):  # noqa: F811
    _rc(swing_crypto_risk=0.0)
    paper[0]()
    full = _book()["positions"]["BTC-USD"]
    vol = float(full["vol_forecast"])
    p.reset_sim(10000, "BTC-USD", ["BTC-USD", "ETH-USD"])
    p.save_sim_state(running=True)
    _rc(swing_limit_orders=False, swing_crypto_risk=0.5 * vol * float(full["size_usd"]) / 10000)
    paper[0]()
    assert _book()["positions"]["BTC-USD"]["size_usd"] == pytest.approx(0.5 * full["size_usd"], rel=0.01)


def test_paper_account_stops_buying_after_the_loss_limit_and_goes_on_after_start(paper):  # noqa: F811
    p.save_sim_state(equity=7900.0)
    paper[0]()
    s = p.load_sim_state()
    assert not _book()["positions"] and s["runtime_config"]["live_loss_stop"] and "Loss limit" in s["risk_warning"]
    _rc(live_loss_stop=False, loss_base=7900.0)  # what Start does
    paper[0]()
    assert _book()["positions"]


def test_withdrawn_money_is_not_a_loss(paper):  # noqa: F811
    p.save_sim_state(equity=6000.0)
    _rc(cumulative_withdrawals=4000.0)
    paper[0]()
    assert _book()["positions"] and not p.load_sim_state()["runtime_config"].get("live_loss_stop")


def test_bad_run_halves_purchases(paper, monkeypatch):  # noqa: F811
    paper[0]()
    full = _book()["positions"]["BTC-USD"]["size_usd"]
    p.reset_sim(10000, "BTC-USD", ["BTC-USD", "ETH-USD"])
    p.save_sim_state(running=True)
    _rc(swing_limit_orders=False)
    monkeypatch.setattr(runner, "position_returns", lambda _t: [-0.2] * 10)
    paper[0]()
    s = p.load_sim_state()
    assert _book()["positions"]["BTC-USD"]["size_usd"] == pytest.approx(full / 2, rel=0.01)
    assert s["runtime_config"]["swing_reality_check"]["status"] == "below" and "half size" in s["risk_warning"]


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "runtime").mkdir()
    monkeypatch.setattr(p, "DB_PATH", backup.DB)
    monkeypatch.setattr(backup, "_done", None)
    p.init_db()
    p.reset_sim(4321, "BTC-USD", ["BTC-USD"])
    return tmp_path


def test_daily_backup_and_repair(folder):
    day = 86400.0
    for n in range(20):
        REAL_TICK(1.8e9 + n * day)
    REAL_TICK(1.8e9 + 19 * day + 60)
    assert len(backup._days()) == backup.KEEP and backup.repair() is None
    for end in ("-wal", "-shm"):
        backup.DB.with_name(backup.DB.name + end).unlink(missing_ok=True)
    raw = bytearray(backup.DB.read_bytes())
    raw[:4096] = b"x" * 4096
    backup.DB.write_bytes(raw)
    newest = backup._days()[0].name
    assert backup.repair() == newest and p.load_sim_state()["equity"] == 4321
    assert list(folder.glob("runtime/damaged-*.db"))


def test_damaged_backup_is_skipped_and_failure_does_not_stop_trading(folder, monkeypatch):
    REAL_TICK(1.8e9)
    REAL_TICK(1.8e9 + 86400)
    (backup._days()[0] / "mia.db").write_bytes(b"broken" * 1000)
    backup.DB.write_bytes(b"broken" * 1000)
    assert backup.repair() == backup._days()[1].name
    monkeypatch.setattr(backup, "make", lambda _d: 1 / 0)
    REAL_TICK(1.8e9 + 5 * 86400)


@pytest.mark.parametrize("fall", [0.30, 0.60])
def test_crash_drill(paper, monkeypatch, fall):  # noqa: F811
    """A coin falls by a third or by more than half in one day, MIA restarts in between, and nothing breaks."""
    cycle, frames, broken = paper
    cycle()
    before = _book()["positions"]["BTC-USD"]
    calm = frames["BTC/USD"]
    low = calm.iloc[[-1]] * (1.0 - fall)

    def load(symbol, timeframe, limit):
        d = frames[symbol]
        if symbol == "BTC/USD" and timeframe != "1d":
            d = pd.concat([calm.iloc[:-1], low])
        return d.tail(limit).rename_axis("timestamp").reset_index()

    monkeypatch.setattr(runner, "load_ohlcv", load)
    cycle()
    assert _book()["positions"]["BTC-USD"]["quantity"] == pytest.approx(before["quantity"])  # no panic sale, nothing bought
    if fall > 0.5:
        assert "No price for open position" in p.load_sim_state()["risk_warning"]  # held until the daily close confirms it
    # The day closes at the low price: the trend is broken, so the position is sold once.
    later = runner.pd.Timestamp("2026-06-02 00:05")
    frames["BTC/USD"] = pd.concat([calm, low.set_axis([pd.Timestamp("2026-06-01")])])
    frames["ETH/USD"] = pd.concat([frames["ETH/USD"], frames["ETH/USD"].iloc[[-1]].set_axis([pd.Timestamp("2026-06-01")])])
    monkeypatch.setattr(runner.time, "time", lambda: later.timestamp())
    cycle()
    cycle()
    trades = p.load_sim_trades(10)
    assert "BTC-USD" not in _book()["positions"] and len(trades) == 1
    assert p.load_sim_state()["equity"] == pytest.approx(10000 + trades[0]["pnl"], abs=0.02)
