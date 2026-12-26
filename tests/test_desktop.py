"""The app's local server: who may talk to it, and what stands between a user and real money."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

import core.persistence as p
from core.markets import FIXED_MIX
from desktop import live_account, secrets_store, server
from tests.test_live import FakeCoinbase

KEY = {"key": "organizations/a/apiKeys/b", "secret": "-----BEGIN EC PRIVATE KEY-----\\nabc\\n-----END EC PRIVATE KEY-----", "quote": "EUR"}


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(p, "DB_PATH", tmp_path / "x.db")
    monkeypatch.setattr(live_account, "_broker", None)
    monkeypatch.setattr(secrets_store, "available", lambda: True)
    monkeypatch.setattr(secrets_store, "_dpapi", lambda _name, raw: raw[::-1])
    return tmp_path


def _client(live=False):
    app = server.create_app("tok", live=live)
    return TestClient(app, base_url="http://127.0.0.1", headers={"X-MIA": "tok"})


def test_only_the_mia_window_gets_in(folder):
    server.prepare_account()
    c = _client()
    assert c.get("/api/overview").json()["mode"] == "sim"
    assert c.get("/api/overview", headers={"X-MIA": "wrong"}).status_code == 403
    assert c.get("/", headers={"Host": "evil.example"}).status_code == 403
    assert "tok" in c.get("/").text and "access-control-allow-origin" not in c.get("/").headers


def test_sim_starts_with_ten_markets_and_has_no_live_routes(folder):
    server.prepare_account()
    c = _client()
    o = c.get("/api/overview").json()
    assert [m["symbol"] for m in o["markets"]] == list(FIXED_MIX) and o["nav"] == 10000
    assert c.post("/api/live/setup", json={}).status_code == 404
    assert c.post("/api/settings", json={"markets": ["SPY"]}).status_code in (200, 400)
    assert c.post("/api/reset", json={"balance": 2500}).status_code == 200
    server.prepare_account()  # reopening the app keeps the chosen balance
    assert c.get("/api/overview").json()["base"] == 2500


@pytest.fixture
def coinbase(folder, monkeypatch):
    fake = FakeCoinbase()
    fake.can_transfer = False
    fake.v3PrivateGetBrokerageKeyPermissions = lambda q: {"can_view": True, "can_trade": True, "can_transfer": fake.can_transfer}
    fake.v3PrivatePostBrokerageOrdersPreview = lambda q: {"errs": []}
    real = live_account.CoinbaseLive
    monkeypatch.setattr(live_account, "CoinbaseLive", lambda k, s, q, client=None: real(k, s, q, client=fake))
    import data.candles

    monkeypatch.setattr(data.candles, "load_ohlcv", lambda *a, **k: __import__("pandas").DataFrame({"close": [100.0]}))
    live_account.prepare()
    return fake


def test_live_needs_a_key_without_transfer_rights(coinbase):
    c = _client(live=True)
    coinbase.can_transfer = True
    r = c.post("/api/live/check", json=KEY)
    assert r.status_code == 400 and "move money" in r.json()["detail"]
    coinbase.can_transfer = False
    assert c.post("/api/live/check", json=KEY).json()["cash"] == 1000
    assert coinbase.sent == 0


def test_live_never_starts_by_accident(coinbase, folder):
    c = _client(live=True)
    assert c.post("/api/start", json={"confirm": "LIVE"}).status_code == 400  # not set up
    assert c.post("/api/live/setup", json={**KEY, "budget": 5000, "max_loss": 0.2}).status_code == 400  # more than there is
    assert c.post("/api/live/setup", json={**KEY, "budget": 100, "max_loss": 0.2}).status_code == 200
    o = c.get("/api/overview").json()
    assert (o["mode"], o["running"], o["base"], o["currency"]) == ("live", False, 100, "EUR")
    assert c.post("/api/start").status_code == 400 and c.post("/api/start", json={"confirm": "yes"}).status_code == 400
    assert c.post("/api/start", json={"confirm": "live"}).status_code == 200
    assert c.post("/api/reset", json={"balance": 1000}).status_code == 400
    raw = (folder / "coinbase.dat").read_bytes()
    assert b"BEGIN EC" not in raw and "BEGIN EC" not in json.dumps(o)


def test_live_limit_and_key_removal(coinbase, folder):
    c = _client(live=True)
    c.post("/api/live/setup", json={**KEY, "budget": 100, "max_loss": 0.2})
    assert c.post("/api/live/limit", json={"budget": 300}).status_code == 200
    assert c.get("/api/overview").json()["live"]["limit"] == 300
    assert c.post("/api/live/limit", json={"budget": 9000}).status_code == 400
    epoch = p.load_swing_book()["epoch"]
    p.commit_swing_book(epoch, {"BTC-USD": {"symbol": "BTC-USD", "quantity": 1}}, {})
    assert c.post("/api/live/forget").status_code == 400  # still holding
    p.commit_swing_book(epoch, {}, {})
    assert c.post("/api/live/forget").status_code == 200
    assert not (folder / "coinbase.dat").exists() and not (folder / "ready").exists()


def test_one_program_per_live_account(folder):
    from desktop.app import only_one

    first = only_one(folder, 0)
    assert first and only_one(folder, 0) is None
    first.close()
    assert only_one(folder, 0)


def test_two_quick_clicks_start_one_engine(tmp_path):
    import os
    import subprocess
    import sys
    import time
    from pathlib import Path

    app = Path(__file__).resolve().parents[1] / "desktop" / "app.py"
    cmd = [sys.executable, str(app), "--no-window"]
    env = {**os.environ, "MIA_DATA": str(tmp_path)}
    both = [subprocess.Popen(cmd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) for _ in range(2)]
    try:
        for _ in range(300):
            ended = [x for x in both if x.poll() is not None]
            if ended:
                break
            time.sleep(0.1)
        assert len(ended) == 1 and ended[0].returncode == 0
    finally:
        for x in both:
            x.kill()
            x.wait()


def test_trading_loop_starts_again_after_an_error():
    calls = []

    def loop():
        calls.append(1)
        if len(calls) < 3:
            raise OSError("database is locked")

    server.keep_running(loop, pause=0)
    assert len(calls) == 3
