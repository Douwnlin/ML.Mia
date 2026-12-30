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
    assert c.post("/api/live/limit", json={"budget": 200}).status_code == 200
    assert c.get("/api/overview").json()["live"]["limit"] == 200
    assert "SIM trial" in c.post("/api/live/limit", json={"budget": 300}).json()["detail"]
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
    cmd = [sys.executable, str(app)]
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


def test_stream_pushes_a_change_at_once(folder):
    import threading
    import time

    import httpx
    import uvicorn

    server.prepare_account()
    web = uvicorn.Server(uvicorn.Config(server.create_app("tok"), port=0, log_config=None))
    threading.Thread(target=web.run, daemon=True).start()
    while not web.started:
        time.sleep(0.02)
    url = f"http://127.0.0.1:{web.servers[0].sockets[0].getsockname()[1]}"
    with httpx.stream("GET", url + "/api/stream", headers={"X-MIA": "tok"}, timeout=5, trust_env=False) as r:
        lines = r.iter_lines()
        assert json.loads(next(lines))["running"] is True
        began = time.monotonic()
        p.save_sim_state(running=False)
        assert json.loads(next(lines))["running"] is False
        assert time.monotonic() - began < 0.5
    web.should_exit = web.force_exit = True


def test_a_button_wakes_the_trading_loop(folder):
    import threading
    import time

    from core import wake

    server.prepare_account()
    wake._bell.clear()
    done = threading.Event()
    threading.Thread(target=lambda: (wake.wait(20), done.set()), daemon=True).start()
    time.sleep(0.05)
    _client().post("/api/stop")
    assert done.wait(1)


def _package(version, extra=None):
    import hashlib
    import io
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("version.json", json.dumps({"version": version, "native": 1}))
        z.writestr("desktop/app.py", "")
        for name in extra or ():
            z.writestr(name, "x")
    data = buf.getvalue()
    return data, {"version": version, "native": 1, "sha256": hashlib.sha256(data).hexdigest()}


@pytest.mark.parametrize("case", ["good", "damaged", "old", "escape", "exe", "native"])
def test_updates(folder, monkeypatch, case):
    from desktop import boot, updater

    data, meta = _package("0.9.0" if case == "old" else "9.0.0", {"escape": ["../evil.py"], "exe": ["run.exe"]}.get(case))
    meta["native"] = 99 if case == "native" else 1
    if case == "damaged":
        data += b"x"
    monkeypatch.setattr(updater, "fetch", lambda name: json.dumps(meta).encode() if name == "update.json" else data)
    u = updater.Updater("1.0.0", folder)
    u.check()
    assert u.ready.is_set() == (case == "good")
    assert not (folder / "evil.py").exists()
    here = folder / "installed"
    here.mkdir()
    (here / "version.json").write_text('{"version": "1.0.0"}')
    if case != "good":
        assert boot.pick(here, folder) == here
        return
    new = folder / "updates" / "9.0.0"
    assert [boot.pick(here, folder) for _ in range(4)] == [new, new, new, here]  # three failed starts, then back
    assert "went back" in updater.Updater("1.0.0", folder).check()
    updater.Updater("9.0.0", folder).started_well()
    assert boot.pick(here, folder) == new


def test_coinbase_box_keeps_a_key_ready_but_starts_nothing(coinbase, folder, monkeypatch):
    sim = _client()
    assert sim.get("/api/overview").json()["coinbase"] == {"saved": False, "used": False}
    coinbase.can_transfer = True
    assert sim.post("/api/coinbase", json=KEY).status_code == 400
    assert not (folder / "live" / "coinbase.dat").exists()
    coinbase.can_transfer = False
    assert sim.post("/api/coinbase", json={"quote": "EUR"}).status_code == 400  # nothing saved yet
    assert sim.post("/api/coinbase", json=KEY).json()["cash"] == 1000
    assert sim.post("/api/coinbase", json={"quote": "EUR"}).json()["cash"] == 1000
    o = sim.get("/api/overview")
    assert o.json()["coinbase"] == {"saved": True, "used": False} and "BEGIN EC" not in o.text and KEY["key"] not in o.text
    assert coinbase.sent == 0 and not (folder / "live" / "ready").exists()
    # LIVE can be set up with it, without typing the key again
    monkeypatch.chdir(folder / "live")
    live = _client(live=True)
    assert live.get("/api/overview").json()["live"]["saved_key"] is True
    assert live.post("/api/start", json={"confirm": "LIVE"}).status_code == 400
    assert live.post("/api/live/setup", json={"quote": "EUR", "budget": 100, "max_loss": 0.2}).status_code == 200
    assert live.get("/api/overview").json()["running"] is False
    monkeypatch.chdir(folder)
    assert sim.get("/api/overview").json()["coinbase"]["used"] is True
    assert sim.delete("/api/coinbase").status_code == 400 and sim.post("/api/coinbase", json=KEY).status_code == 400
    assert live.post("/api/coinbase", json=KEY).status_code == 404


def test_background_setting(folder, monkeypatch):
    server.prepare_account()
    c = _client()
    monkeypatch.setenv("MIA_HOSTED", "1")
    assert c.get("/api/overview").json()["background"] == {"on": True, "works": False, "reopen": True}
    monkeypatch.setenv("MIA_TRAY", "1")
    c.post("/api/settings", json={"background": False})
    assert c.get("/api/overview").json()["background"] == {"on": False, "works": True, "reopen": False}
    assert json.loads((folder / "app.json").read_text()) == {"background": False}


def test_replay_runs_beside_the_account(folder, monkeypatch):
    import sys
    import time

    import numpy as np
    import pandas as pd

    from desktop import replay

    days = pd.date_range("2022-01-01", periods=900)
    rng = np.random.default_rng(1)
    panel = {}
    for s in ("BTC-USD", "ETH-USD"):
        c = 100 * np.exp(np.cumsum(rng.normal(0.001, 0.03, 900)))
        panel[s] = pd.DataFrame({"open": c, "high": c * 1.02, "low": c * 0.98, "close": c, "volume": 1.0}, index=days)
    monkeypatch.setattr(replay, "_prices", lambda funds: panel)
    server.prepare_account()
    before = p.load_sim_state()
    assert replay.main(["2024-01-01", "2030-01-01", "steady"]) == 0
    r = json.loads((folder / "replay.json").read_text())
    assert r["end"] == str(days[-1].date()) and r["funds"] is False
    assert r["curve"][-1][1] == pytest.approx(10000 * (1 + r["result"]), abs=0.02)
    assert sum(m["trades"] for m in r["markets"]) == r["count"] == len(r["trades"]) and not replay.STATUS.exists()
    assert p.load_sim_state()["equity"] == before["equity"]

    job = replay.Replay([sys.executable, "-c", "import time; time.sleep(30)"])
    c = TestClient(server.create_app("tok", replay=job), base_url="http://127.0.0.1", headers={"X-MIA": "tok"})
    body = {"start": "2026-03-01", "end": "2026-12-01"}
    assert c.post("/api/replay", json={**body, "end": "2026-03-10"}).status_code == 400
    assert c.post("/api/replay", json={**body, "start": "2026-99-01"}).status_code == 400
    assert c.post("/api/replay", json=body).status_code == 200 and c.post("/api/replay", json=body).status_code == 409
    assert c.get("/api/replay").json()["running"] is True
    c.delete("/api/replay")
    time.sleep(0.1)
    assert c.get("/api/replay").json()["running"] is False
    assert _client(live=True).get("/api/replay").status_code == 404


def test_chart_joins_market_wide_and_live_candles(monkeypatch):
    from data import chart_data as cd

    assert [cd.kind(x) for x in ("spy", "AAPL", "BRK.B", "doge/usd")] == ["fund", "fund", "fund", "crypto"]
    for bad in ("", "../x", "A B", "TOOLONG"):
        with pytest.raises(cd.UnknownSymbol):
            cd.kind(bad)
    bar = lambda t, o, h, low, c, v: {"t": t, "o": o, "h": h, "l": low, "c": c, "v": v}  # noqa: E731
    feeds = {
        "sip": [bar("2026-12-22T13:00:00Z", 9, 9, 9, 9, 9), bar("2026-12-22T15:50:00Z", 10, 12, 9, 11, 100)],
        "iex": [bar("2026-12-22T15:50:00Z", 11, 13, 10, 12, 5), bar("2026-12-22T15:55:00Z", 12, 12, 12, 12, 1)],
    }
    monkeypatch.setattr(cd, "_alpaca", lambda path, params: {"bars": feeds[params["feed"]]})
    rows = cd._stock("SPY", "5Min", 288, 6)
    assert [r[1:] for r in rows] == [[10, 13, 9, 12, 105], [12, 12, 12, 12, 1]]  # the pre-market candle is left out
