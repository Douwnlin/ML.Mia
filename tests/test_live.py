"""LIVE orders against a simulated Coinbase: nothing here talks to the real one."""

from __future__ import annotations

import ccxt
import numpy as np
import pandas as pd
import pytest

import core.persistence as p
import pipeline.live_runner as live
import pipeline.swing_runner as runner
from core.config_runtime import clamp_runtime_config
from core.execution import ExecutionModel
from execution.coinbase_live import CoinbaseLive, Rejected, clean_secret, floor_to

START = pd.Timestamp("2026-06-02 15:00")


class FakeCoinbase:
    """Answers with the field names of the Advanced Trade API."""

    def __init__(self):
        self.price = 100.0
        self.cash, self.coins = 1000.0, 0.0
        self.orders, self.by_client = {}, {}
        self.timeouts = 0  # accept this many orders but lose the answer
        self.fill_share = 1.0
        self.instant = True
        self.sent = 0

    def v3PrivateGetBrokerageProductsProductId(self, q):
        if q["product_id"] != "BTC-EUR":
            raise ccxt.BadRequest("unknown product")
        return {"base_increment": "0.0001", "price_increment": "0.01", "quote_increment": "0.01", "base_min_size": "0.001", "quote_min_size": "1", "trading_disabled": False}

    def v3PrivateGetBrokerageAccounts(self, q):
        v = lambda x: {"value": str(x)}  # noqa: E731
        return {"accounts": [{"currency": "EUR", "available_balance": v(self.cash), "hold": v(0)}, {"currency": "BTC", "available_balance": v(self.coins), "hold": v(0)}], "has_next": False}

    def v3PrivatePostBrokerageOrders(self, q):
        cid = q["client_order_id"]
        if cid not in self.by_client:
            self.sent += 1
            kind, cfg = next(iter(q["order_configuration"].items()))
            oid = f"x{len(self.orders)}"
            self.by_client[cid] = oid
            self.orders[oid] = {"side": q["side"], "kind": kind, "base": float(cfg["base_size"]), "limit": float(cfg["limit_price"]), "filled": 0.0, "status": "OPEN", "fees": 0.0, "value": 0.0}
            if self.instant or kind == "sor_limit_ioc":
                self.trade(oid, self.fill_share)
            if kind == "sor_limit_ioc" and self.orders[oid]["status"] == "OPEN":
                self.orders[oid]["status"] = "CANCELLED"
        if self.timeouts:
            self.timeouts -= 1
            raise ccxt.RequestTimeout("lost")
        return {"success": True, "success_response": {"order_id": self.by_client[cid]}}

    def trade(self, oid, share):
        o = self.orders[oid]
        qty = o["base"] * share - o["filled"]
        value, fee = qty * self.price, qty * self.price * 0.0025
        sign = 1 if o["side"] == "BUY" else -1
        self.coins += sign * qty
        self.cash -= sign * value + fee
        o.update(filled=o["filled"] + qty, value=o["value"] + value, fees=o["fees"] + fee)
        if o["filled"] >= o["base"] - 1e-12:
            o["status"] = "FILLED"

    def v3PrivateGetBrokerageOrdersHistoricalOrderId(self, q):
        o = self.orders[q["order_id"]]
        avg = o["value"] / o["filled"] if o["filled"] else 0
        return {"order": {"status": o["status"], "filled_size": str(o["filled"]), "average_filled_price": str(avg), "total_fees": str(o["fees"]), "settled": True}}

    def v3PrivatePostBrokerageOrdersBatchCancel(self, q):
        for oid in q["order_ids"]:
            if self.orders[oid]["status"] == "OPEN":
                self.orders[oid]["status"] = "CANCELLED"
        return {"results": [{"success": True}]}


@pytest.fixture
def desk(tmp_path, monkeypatch):
    monkeypatch.setattr(p, "DB_PATH", tmp_path / "live.db")
    p.init_db()
    p.reset_sim(500, "BTC-USD", ["BTC-USD"])
    p.save_sim_state(running=True)
    p.update_runtime_config(lambda _: clamp_runtime_config({}))
    runner.reset_caches()
    clock, cb = [START.timestamp()], FakeCoinbase()
    monkeypatch.setattr(runner.time, "time", lambda: clock[0])
    monkeypatch.setattr(runner, "_get_model", lambda _k: None)
    monkeypatch.setattr(ExecutionModel, "apply_latency", lambda self: None)
    trend = [0.01]

    def load(symbol, timeframe, limit):
        if timeframe == "1d":
            n, end = 299, pd.Timestamp(clock[0], unit="s").normalize() - pd.Timedelta(days=1)
            c = 100 * np.exp(np.cumsum(np.random.default_rng(3).normal(trend[0], 0.03, n)))
            c = c / c[-1] * 100
            return pd.DataFrame({"timestamp": pd.date_range(end=end, periods=n), "open": c, "high": c * 1.01, "low": c * 0.99, "close": c, "volume": 1e6})
        assert symbol == "BTC/EUR"
        return pd.DataFrame({"timestamp": [pd.Timestamp(clock[0], unit="s")], "open": cb.price, "high": cb.price, "low": cb.price, "close": cb.price, "volume": 1e6})

    monkeypatch.setattr(runner, "load_ohlcv", load)
    broker = CoinbaseLive("k", "s", "EUR", client=cb)

    class Desk:
        fake = cb

        def step(self, seconds=20):
            clock[0] += seconds
            runner.reset_caches()
            return live.live_step(broker, ExecutionModel(), live._Alerts())

        def end_trend(self):
            trend[0] = -0.01

        @property
        def book(self):
            return p.load_swing_book()

    return Desk()


def _ties(d):
    """MIA's books against Coinbase's: same coins, same money."""
    held = sum(x["quantity"] for x in d.book["positions"].values())
    assert held == pytest.approx(d.fake.coins, abs=1e-9)
    if not held:
        assert p.load_sim_state()["equity"] - 500 == pytest.approx(d.fake.cash - 1000, abs=0.02)


def test_buy_and_sell_match_coinbase_to_the_cent(desk):
    desk.step()
    desk.step()
    pos = desk.book["positions"]["BTC-USD"]
    assert 0 < pos["quantity"] * pos["entry"] <= 500 * 0.35 + 1  # sized on the limit, not on the 1,000 in the account
    assert p.load_sim_audit_trades()[0]["action"] == "BUY"
    _ties(desk)
    desk.end_trend()
    desk.fake.price = 90.0
    desk.step(86400)
    desk.step()
    assert desk.book["positions"] == {}
    _ties(desk)


def test_lost_answer_does_not_buy_twice(desk):
    desk.fake.timeouts = 2
    for _ in range(5):
        desk.step()
    assert desk.fake.sent == 1
    _ties(desk)


def test_partial_fill_is_completed_after_the_wait(desk):
    desk.fake.instant = False
    desk.step()
    (oid,) = desk.fake.orders
    desk.fake.trade(oid, 0.4)
    desk.step()
    assert desk.book["positions"] == {}  # still waiting
    desk.step(6 * 3600)
    desk.step()
    desk.step()
    assert len(desk.fake.orders) == 2
    assert desk.book["positions"]["BTC-USD"]["quantity"] == pytest.approx(sum(o["filled"] for o in desk.fake.orders.values()))
    _ties(desk)


def test_order_cancelled_by_hand_is_not_chased(desk):
    desk.fake.instant = False
    desk.step()
    desk.fake.orders["x0"]["status"] = "CANCELLED"
    desk.step()
    assert all(o["kind"] == "limit_limit_gtd" for o in desk.fake.orders.values())


def test_stop_cancels_waiting_orders_and_keeps_coins(desk):
    desk.fake.instant = False
    desk.step()
    desk.fake.trade("x0", 0.5)
    p.save_sim_state(running=False)
    desk.step()
    desk.step()
    sent = desk.fake.sent
    desk.step()
    assert desk.book["orders"] == {} and desk.fake.sent == sent == 1
    assert desk.fake.orders["x0"]["status"] == "CANCELLED"
    _ties(desk)


def test_sell_everything_closes_and_stops(desk):
    desk.step()
    desk.step()
    assert desk.fake.coins > 0
    p.update_runtime_config(lambda c: {**c, "live_sell_all": True})
    for _ in range(3):
        desk.step()
    assert desk.fake.coins == pytest.approx(0, abs=1e-9)
    assert p.load_sim_state()["running"] is False
    _ties(desk)


def test_missing_coins_pause_trading(desk):
    desk.step()
    desk.step()
    desk.fake.coins /= 2
    out = desk.step()
    assert out["ok"] is False and "paused" in p.load_sim_state()["risk_warning"]


def test_loss_limit_blocks_purchases_for_good(desk):
    p.save_sim_state(equity=390.0)
    desk.step()
    assert desk.fake.sent == 0
    p.save_sim_state(equity=500.0)
    desk.step()
    assert desk.fake.sent == 0  # stays on until the user starts MIA again


def test_never_spends_more_than_the_account_holds(desk):
    desk.fake.cash = 50.0
    desk.step()
    desk.step()
    assert desk.fake.cash >= 0


def test_refused_order_is_reported(desk, monkeypatch):
    monkeypatch.setattr(desk.fake, "v3PrivatePostBrokerageOrders", lambda q: {"success": False, "error_response": {"message": "Insufficient balance"}})
    desk.step()
    assert desk.book == {"epoch": desk.book["epoch"], "positions": {}, "orders": {}}
    assert any("Insufficient balance" in str(r.get("reason")) for r in p.load_replay_steps(50))


def test_key_and_number_formats():
    assert clean_secret('"-----BEGIN EC PRIVATE KEY-----\\nabc\\n-----END EC PRIVATE KEY-----\\n"').count("\n") == 3
    assert floor_to(0.12349, "0.0001") == "0.1234" and floor_to(1e-7, "0.00000001") == "0.0000001"
    with pytest.raises(Rejected):
        CoinbaseLive("k", "s", "EUR", client=FakeCoinbase())._call("v3PrivateGetBrokerageProductsProductId", {"product_id": "ETH-EUR"})
