"""Stocks, gold and silver beside crypto: price feed, opening hours, costs and the confidence record."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

import core.persistence as persistence
import data.fund_candles as feed
import pipeline.swing_runner as runner
from core.confidence_check import check_confidence
from core.config_runtime import clamp_runtime_config
from core.execution import ExecutionModel
from core.execution_router import ExecutionRouter
from core.markets import FIXED_MIX, in_trading_hours, market_open, market_type
from core.oms import OrderManager
from core.sim_exchange import SimPaperExchange
from core.swing_engine import closed_daily_bars, target_weight

TUESDAY = pd.Timestamp("2026-06-02 15:00")  # 11:00 in New York


class _Reply:
    def __init__(self, body, status=200):
        self._body, self.status_code, self.text = body, status, str(body)

    def json(self):
        return self._body


def _bar(t, c):
    return {"t": t, "o": c, "h": c + 1, "l": c - 1, "c": c, "v": 10, "n": 1, "vw": c}


@pytest.fixture
def keys(monkeypatch):
    monkeypatch.setenv("ALPACA_API_KEY", "k")
    monkeypatch.setenv("ALPACA_API_SECRET", "s")
    feed.clear_cache()
    yield
    feed.clear_cache()


def test_feed_joins_pages_and_shares_one_request(keys, monkeypatch):
    calls = []

    def get(url, params, headers, timeout):
        calls.append(dict(params))
        if "page_token" not in params:
            return _Reply({"bars": {"GLD": [_bar("2026-05-29T04:00:00Z", 300)]}, "next_page_token": "n"})
        return _Reply({"bars": {"GLD": [_bar("2026-06-01T04:00:00Z", 301)], "SPY": [_bar("2026-06-01T04:00:00Z", 700)]}})

    monkeypatch.setattr(feed.requests, "get", get)
    monkeypatch.setattr(feed.time, "time", lambda: TUESDAY.timestamp())
    gld = feed.load_fund_ohlcv("GLD", "1d", 300)
    assert list(gld["timestamp"]) == [pd.Timestamp("2026-05-29"), pd.Timestamp("2026-06-01")]
    assert float(feed.load_fund_ohlcv("SPY", "1d", 300)["close"].iloc[-1]) == 700
    assert len(calls) == 2 and calls[0]["adjustment"] == "all"
    assert calls[0]["end"] <= "2026-06-02T14:45:00Z"  # free plan: nothing newer than 15 minutes


def test_feed_errors_are_clear(keys, monkeypatch):
    monkeypatch.setattr(feed.requests, "get", lambda *a, **k: _Reply({"message": "forbidden"}, 403))
    with pytest.raises(feed.FundFeedError, match="403"):
        feed.load_fund_ohlcv("SPY", "1d", 10)
    monkeypatch.delenv("ALPACA_API_KEY")
    with pytest.raises(feed.FundFeedError, match="ALPACA_API_KEY"):
        feed.load_fund_ohlcv("SPY", "1d", 10)


def test_opening_hours_follow_new_york_time():
    assert in_trading_hours("SPY", pd.Timestamp("2026-06-02 13:30"))  # summer: 09:30 is 13:30 UTC
    assert not in_trading_hours("SPY", pd.Timestamp("2026-01-06 13:30"))  # winter: 14:30 UTC
    assert in_trading_hours("SPY", pd.Timestamp("2026-01-06 14:30"))
    assert not in_trading_hours("SPY", pd.Timestamp("2026-06-06 15:00"))  # Saturday
    assert in_trading_hours("BTC-USD", pd.Timestamp("2026-06-06 03:00"))
    holiday = pd.Timestamp("2026-07-03 15:00")
    assert not market_open("SPY", holiday, pd.Timestamp("2026-07-02 19:59"))


def test_fund_day_is_final_after_the_close():
    raw = pd.DataFrame({"timestamp": pd.to_datetime(["2026-06-01", "2026-06-02"]), "high": 1.0, "low": 1.0, "close": 1.0})
    assert len(closed_daily_bars(raw, TUESDAY, "SPY")) == 1
    assert len(closed_daily_bars(raw, pd.Timestamp("2026-06-02 20:16"), "SPY")) == 2
    assert len(closed_daily_bars(raw, pd.Timestamp("2026-06-02 20:16"), "BTC-USD")) == 1


def test_risk_budget_is_split_over_selected_markets():
    rc = clamp_runtime_config({})
    assert target_weight(0.8, {**rc, "_markets": 10}) == pytest.approx(target_weight(0.8, {**rc, "_markets": 5}) / 2)


def _trending(symbol, n=299):
    idx = pd.bdate_range(end="2026-06-01", periods=n) if market_type(symbol).name == "fund" else pd.date_range(end="2026-06-01", periods=n)
    c = 100 * np.exp(np.cumsum(np.random.default_rng(3).normal(0.012, 0.035, n)))
    return pd.DataFrame({"timestamp": idx, "open": c, "high": c * 1.01, "low": c * 0.99, "close": c, "volume": 1e6})


@pytest.fixture
def mixed(tmp_path, monkeypatch):
    monkeypatch.setattr(persistence, "DB_PATH", tmp_path / "m.db")
    persistence.init_db()
    persistence.reset_sim(10000, "BTC-USD", list(FIXED_MIX))
    persistence.save_sim_state(running=True, runtime_config=clamp_runtime_config({"swing_limit_orders": False, "swing_crypto_risk": 0.0, "swing_core_share": 0.0}))
    monkeypatch.setattr(ExecutionModel, "apply_latency", lambda self: None)
    monkeypatch.setattr(runner, "_get_model", lambda _kind: None)
    clock = [TUESDAY]
    frames = {s: _trending(s) for s in FIXED_MIX}
    monkeypatch.setattr(runner.time, "time", lambda: clock[0].timestamp())

    def load(symbol, timeframe, limit):
        s = symbol.replace("/", "-")
        if timeframe == "1d":
            return frames[s].tail(limit)
        px = float(frames[s]["close"].iloc[-1])
        at = clock[0] if in_trading_hours(s, clock[0]) else pd.Timestamp("2026-06-01 19:59")
        return pd.DataFrame({"timestamp": [at], "open": px, "high": px, "low": px, "close": px, "volume": 1e6})

    monkeypatch.setattr(runner, "load_ohlcv", load)

    def cycle(at):
        clock[0] = pd.Timestamp(at)
        runner.reset_caches()
        ex, sim = ExecutionModel(), SimPaperExchange()
        ex.fee_rate = 0.005
        router = ExecutionRouter("SIM", sim, OrderManager(sim, on_update=persistence.save_order))
        alerts = type("A", (), {"alert": lambda self, *a: None})()
        return runner.run_swing_cycle(persistence.load_sim_state(), execution=ex, router=router, sim_ex=sim, alerts=alerts)

    return cycle


def test_all_ten_markets_trade_but_funds_wait_for_the_open(mixed):
    out = mixed("2026-06-02 03:00")
    assert set(persistence.load_swing_book()["positions"]) == {s for s in FIXED_MIX if s.endswith("-USD")}
    assert out["decisions"]["GLD"].action == "WAIT" and "market opens" in out["decisions"]["GLD"].reason
    mixed("2026-06-02 15:00")
    book = persistence.load_swing_book()["positions"]
    assert set(book) == set(FIXED_MIX)
    gld, btc = book["GLD"], book["BTC-USD"]
    assert gld["entry_fee_remaining"] == pytest.approx(0.001 * gld["quantity"] * gld["entry"], rel=1e-6)
    assert btc["entry_fee_remaining"] == pytest.approx(0.005 * btc["quantity"] * btc["entry"], rel=1e-6)


def test_missing_fund_keys_do_not_stop_crypto(mixed, monkeypatch):
    load = runner.load_ohlcv

    def broken(symbol, timeframe, limit):
        if not symbol.endswith("/USD"):
            raise feed.FundFeedError("stock and metal prices need ALPACA_API_KEY")
        return load(symbol, timeframe, limit)

    monkeypatch.setattr(runner, "load_ohlcv", broken)
    mixed("2026-06-02 15:00")
    assert set(persistence.load_swing_book()["positions"]) == {s for s in FIXED_MIX if s.endswith("-USD")}
    assert "ALPACA_API_KEY" in persistence.load_sim_state()["risk_warning"]


def test_confidence_check_tells_skill_from_luck():
    rng = np.random.default_rng(1)
    x = rng.normal(0, 0.1, 80)
    assert check_confidence(list(zip(x[:20], x[:20])))["status"] == "collecting"
    assert check_confidence(list(zip(x, x + rng.normal(0, 0.03, 80))))["status"] == "proven"
    assert check_confidence(list(zip(x, rng.normal(0, 0.1, 80))))["status"] == "no better than random"
