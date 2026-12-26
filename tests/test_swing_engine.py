"""Swing engine: decisions, paper fills, restart safety and no look-ahead."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

import core.persistence as persistence
import pipeline.swing_runner as runner
from core.config_runtime import clamp_runtime_config, default_runtime_config
from core.execution import ExecutionModel
from core.execution_router import ExecutionRouter
from core.oms import OrderManager
from core.sim_exchange import SimPaperExchange
from core.strategy_manager import get_strategy_performance, is_strategy_allowed
from core.ml.dip_model import dip_exit
from core.swing_engine import (
    Signals,
    closed_daily_bars,
    compute_signals,
    decide_dip,
    decide_swing,
    target_weight,
    trend_scores,
    trend_state,
)
from core.swing_training import train_bundle

NOW = pd.Timestamp("2026-06-01 00:05")


def _daily(drift: float, n: int = 299, seed: int = 1, start_price: float = 100.0) -> pd.DataFrame:
    r = np.random.default_rng(seed).normal(drift, 0.02, n)
    c = start_price * np.exp(np.cumsum(r))
    idx = pd.date_range(end=NOW.normalize() - pd.Timedelta(days=1), periods=n, freq="D")
    return pd.DataFrame({"open": c, "high": c * 1.01, "low": c * 0.99, "close": c, "volume": 1e6}, index=idx)


def _decide(daily, held=0.0, bundle=None, **rc):
    cfg = {**default_runtime_config(), **rc}
    return decide_swing(compute_signals("BTC-USD", daily, daily, bundle=bundle, now=NOW), cfg, held)


def test_buys_uptrend_and_skips_downtrend():
    up, down = _decide(_daily(0.01)), _decide(_daily(-0.01))
    assert up.action == "BUY" and 0 < up.target_weight <= 0.35
    assert down.action == "WAIT" and "No trend" in down.reason


def test_exits_when_trend_ends_and_trims_when_risk_is_high():
    assert _decide(_daily(-0.01), held=0.1).action == "EXIT"
    assert _decide(_daily(0.01), held=0.6).action == "TRIM"
    assert _decide(_daily(0.01), held=0.05).action == "HOLD"


def test_short_or_stale_history_never_buys_or_sells():
    d = _daily(0.01)
    assert _decide(d.tail(50)).action == "BLOCK"
    assert _decide(d.iloc[:-10]).action == "BLOCK"
    assert _decide(d.iloc[:-10], held=0.1).action == "HOLD"


def test_unfinished_day_is_ignored():
    d = _daily(0.01)
    raw = pd.concat([d, d.tail(1).set_axis([NOW.normalize()])]).rename_axis("timestamp").reset_index()
    assert closed_daily_bars(raw, NOW).index[-1] == NOW.normalize() - pd.Timedelta(days=1)


def test_trend_state_matches_when_future_is_hidden():
    c = _daily(0.0, seed=5)["close"]
    full = trend_state(trend_scores(c))
    for cut in (150, 200, 250):
        assert trend_state(trend_scores(c.iloc[:cut])).iloc[-1] == full.iloc[cut - 1]


def test_wilder_coin_gets_smaller_size():
    rc = default_runtime_config()
    assert target_weight(0.4, rc) > target_weight(1.2, rc) > 0
    assert target_weight(float("nan"), rc) == 0.0


def test_training_ignores_outcomes_after_cutoff():
    panel = {"BTC-USD": _daily(0.001, 700, 1), "ETH-USD": _daily(0.001, 700, 2)}
    until = panel["BTC-USD"].index[500]
    changed = {s: d.copy() for s, d in panel.items()}
    for d in changed.values():
        d.loc[d.index >= until, ["open", "high", "low", "close"]] *= 3.0
    a, b = train_bundle(panel, until=until), train_bundle(changed, until=until)
    assert a["rows"] == b["rows"] and a["edge_base_rate"] == b["edge_base_rate"]
    kw = {"held": 0.0}
    assert _decide(_daily(0.01), bundle=a, **kw).vol_forecast == _decide(_daily(0.01), bundle=b, **kw).vol_forecast


def test_uncovered_coin_is_blocked():
    panel = {"BTC-USD": _daily(0.001, 700, 1), "ETH-USD": _daily(0.001, 700, 2)}
    bundle = {**train_bundle(panel), "symbols": ["ETH-USD"]}
    assert _decide(_daily(0.01), bundle=bundle).action == "BLOCK"


# ---- paper cycle ----------------------------------------------------------


class _Alerts:
    def alert(self, *_a, **_k):
        pass


@pytest.fixture
def paper(tmp_path, monkeypatch):
    monkeypatch.setattr(persistence, "DB_PATH", tmp_path / "t.db")
    persistence.init_db()
    persistence.reset_sim(10000, "BTC-USD", ["BTC-USD", "ETH-USD"])
    persistence.save_sim_state(running=True, runtime_config=clamp_runtime_config({"swing_limit_orders": False}))
    monkeypatch.setattr(runner.time, "time", lambda: NOW.timestamp())
    monkeypatch.setattr(runner, "_get_model", lambda: None)
    monkeypatch.setattr(ExecutionModel, "apply_latency", lambda self: None)
    frames = {"BTC/USD": _daily(0.01, seed=1), "ETH/USD": _daily(-0.01, seed=2)}
    broken: set[str] = set()

    def load(symbol, timeframe, limit):
        if symbol in broken:
            raise RuntimeError("timeout")
        return frames[symbol].tail(limit).rename_axis("timestamp").reset_index()

    monkeypatch.setattr(runner, "load_ohlcv", load)

    def cycle():
        runner.reset_caches()
        ex = ExecutionModel()
        ex.fee_rate = 0.005
        sim = SimPaperExchange()
        router = ExecutionRouter("SIM", sim, OrderManager(sim, on_update=persistence.save_order))
        return runner.run_swing_cycle(
            persistence.load_sim_state(), execution=ex, router=router, sim_ex=sim, alerts=_Alerts()
        )

    return cycle, frames, broken


def test_cycle_buys_once_survives_restart_and_books_exit(paper):
    cycle, frames, _ = paper
    cycle()
    cycle()  # a fresh router/cache each time: same as a restart
    rc = persistence.load_sim_state()["runtime_config"]
    assert list(rc["swing_positions"]) == ["BTC-USD"]
    assert len(persistence.load_sim_audit_trades()) == 1
    entry = rc["swing_positions"]["BTC-USD"]

    down = frames["BTC/USD"].copy()
    down.iloc[-60:] = down.iloc[-60:].to_numpy() * np.linspace(1.0, 0.5, 60)[:, None]
    frames["BTC/USD"] = down
    cycle()
    state = persistence.load_sim_state()
    assert state["runtime_config"]["swing_positions"] == {}
    (trade,) = persistence.load_sim_trades()
    qty, px = entry["quantity"], trade["exit"]
    expected = (px - entry["entry"]) * qty - 0.005 * qty * (px + entry["entry"])
    assert trade["pnl"] == pytest.approx(expected, abs=0.02)
    assert state["equity"] == pytest.approx(10000 + trade["pnl"], abs=0.02)


def test_missing_price_for_held_coin_changes_nothing(paper):
    cycle, _, broken = paper
    cycle()
    before = persistence.load_sim_state()
    broken.add("BTC/USD")
    assert cycle()["ok"] is False
    after = persistence.load_sim_state()
    assert after["equity"] == before["equity"]
    assert after["runtime_config"]["swing_positions"] == before["runtime_config"]["swing_positions"]


def test_paused_trading_blocks_entry(paper):
    cycle, *_ = paper
    persistence.save_sim_state(runtime_config=clamp_runtime_config({"trading_enabled": False, "swing_limit_orders": False}))
    cycle()
    assert persistence.load_sim_audit_trades() == []


def _tape(monkeypatch, frames, clock):
    """Minute candles that can move intraday while the daily history stays fixed."""
    tape: list[tuple[float, float, float, float]] = []

    def load(symbol, timeframe, limit):
        d = frames[symbol]
        if timeframe == "1d" or symbol != "BTC/USD":
            return d.tail(limit).rename_axis("timestamp").reset_index()
        rows = [(pd.Timestamp(t, unit="s"), c, h, lo, c, 1e6) for t, h, lo, c in tape]
        return pd.DataFrame(rows, columns=["timestamp", "open", "high", "low", "close", "volume"])

    monkeypatch.setattr(runner, "load_ohlcv", load)
    monkeypatch.setattr(runner.time, "time", lambda: clock[0])
    return tape


def test_limit_order_waits_fills_on_trade_through_and_takes_partial_profit(paper, monkeypatch):
    cycle, frames, _ = paper
    persistence.save_sim_state(runtime_config=clamp_runtime_config({}))
    clock = [NOW.timestamp()]
    tape = _tape(monkeypatch, frames, clock)
    px = float(frames["BTC/USD"]["close"].iloc[-1])
    rc = lambda: persistence.load_sim_state()["runtime_config"]  # noqa: E731

    tape.append((clock[0] - 60, px, px, px))
    cycle()
    assert rc()["swing_orders"]["BTC-USD"]["limit"] == pytest.approx(px) and not rc()["swing_positions"]

    clock[0] += 120
    tape.append((clock[0] - 60, px * 1.001, px, px))  # touched, not traded through
    cycle()
    assert not rc()["swing_positions"]

    clock[0] += 120
    tape.append((clock[0] - 60, px, px * 0.998, px))
    cycle()
    pos = rc()["swing_positions"]["BTC-USD"]
    assert pos["entry"] == pytest.approx(px) and pos["take_profit"] > px
    assert pos["entry_fee_remaining"] == pytest.approx(0.0025 * pos["quantity"] * px, rel=1e-6)

    clock[0] += 120
    top = pos["take_profit"] * 1.01
    tape.append((clock[0] - 60, top, px, px))
    cycle()
    cycle()  # must not sell a second time
    left = rc()["swing_positions"]["BTC-USD"]
    assert left["quantity"] == pytest.approx(pos["quantity"] / 2, rel=1e-3) and left["take_profit"] is None
    assert len(persistence.load_sim_trades()) == 1
    assert rc()["swing_stats"]["positions"] == 0  # position still open: not a win yet


def test_unfilled_limit_goes_to_market_at_taker_fee(paper, monkeypatch):
    cycle, frames, _ = paper
    persistence.save_sim_state(runtime_config=clamp_runtime_config({}))
    clock = [NOW.timestamp()]
    tape = _tape(monkeypatch, frames, clock)
    px = float(frames["BTC/USD"]["close"].iloc[-1])
    tape.append((clock[0] - 60, px, px, px))
    cycle()
    clock[0] += 6 * 3600 + 60
    tape.append((clock[0] - 60, px * 1.02, px * 1.01, px * 1.02))
    cycle()
    pos = persistence.load_sim_state()["runtime_config"]["swing_positions"]["BTC-USD"]
    assert pos["entry"] > px * 1.02
    assert pos["entry_fee_remaining"] == pytest.approx(0.005 * pos["quantity"] * pos["entry"], rel=1e-6)


def _dip_signal(**k):
    base = dict(
        bar_date="2026-05-31", trend_on=True, trend_score=0.67, vol=0.6, close=95.0, ma10=100.0, ma100=80.0, dip=True, dip_prob=0.8
    )
    return Signals("BTC-USD", **{**base, **k})


def test_dip_needs_setup_score_and_steady_profile():
    rc = default_runtime_config()
    assert decide_dip(_dip_signal(), rc, None).action == "BUY"
    assert decide_dip(_dip_signal(dip_prob=0.6), rc, None).action == "BLOCK"
    assert decide_dip(_dip_signal(dip_prob=None), rc, None).action == "BLOCK"
    assert decide_dip(_dip_signal(dip=False), rc, None).action == "WAIT"
    assert decide_dip(_dip_signal(), {**rc, "swing_profile": "trend"}, None).action == "WAIT"


def test_dip_exits():
    rc = default_runtime_config()
    assert dip_exit(101, 100, 80, 1) and dip_exit(95, 100, 80, 10) and dip_exit(77, 100, 80, 1)
    assert dip_exit(95, 100, 80, 3) is None
    # The day before the purchase must not trigger an exit.
    assert decide_dip(_dip_signal(close=120.0), rc, "2026-06-01", 0).action == "HOLD"
    assert decide_dip(_dip_signal(close=120.0), rc, "2026-05-31", 1).action == "EXIT"


def test_win_rate_counts_positions_not_partial_sales():
    row = lambda full, pnl: {"features_json": f'{{"full_position_close": {full}, "position_pnl": {pnl}}}'}  # noqa: E731
    s = runner.closed_position_stats([row("false", 5), row("true", -3), row("false", 9), row("true", 4)])
    assert (s["positions"], s["win_rate"], s["net_usd"]) == (2, 0.5, 1.0)


def test_only_active_in_running_paper_mode():
    rc = default_runtime_config()
    assert runner.swing_active({"running": True, "execution_mode": "SIM"}, rc)
    assert not runner.swing_active({"running": False, "execution_mode": "SIM"}, rc)
    for mode in ("LIVE", "SANDBOX"):
        assert not runner.swing_active({"running": True, "execution_mode": mode}, rc)
    assert not runner.swing_active({"running": True}, {**rc, "swing_enabled": False})


# ---- fixes to existing behaviour ------------------------------------------


def test_one_loss_no_longer_benches_a_strategy():
    now = pd.Timestamp.now(tz="UTC")
    loss = {"strategy": "MR", "pnl": -1.0, "timestamp": now.isoformat()}
    old = {**loss, "timestamp": (now - pd.Timedelta(days=30)).isoformat()}
    kw = {"min_trades": 10, "window_days": 7}
    assert is_strategy_allowed("MR", get_strategy_performance([loss], **kw))
    assert is_strategy_allowed("MR", get_strategy_performance([old] * 20, **kw))
    assert not is_strategy_allowed("MR", get_strategy_performance([loss] * 10, **kw))
    assert not is_strategy_allowed("MR", get_strategy_performance([loss]))  # LIVE rule unchanged


def test_replay_returns_newest_steps_in_order(tmp_path, monkeypatch):
    monkeypatch.setattr(persistence, "DB_PATH", tmp_path / "r.db")
    persistence.init_db()
    for i in range(10):
        persistence.log_replay_step({"i": i})
    assert [x["i"] for x in persistence.load_replay_steps(3)] == [7, 8, 9]
