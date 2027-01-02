"""
Local server behind the MIA window. It answers only the MIA window on this computer.

One server per account: SIM (paper) and LIVE (real money on Coinbase) run as separate processes with
separate databases. LIVE starts only after the user has saved a key, set a limit and typed LIVE.
"""

from __future__ import annotations

import asyncio
import json
import os
import secrets
import sqlite3
import threading
import time
import traceback
from pathlib import Path

import pandas as pd
from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from core import persistence as db
from core import learning, phone, wake
from core.config_runtime import clamp_runtime_config
from core.markets import CRYPTO_MIX, FIXED_MIX, FUNDS, in_trading_hours, is_fund
from core.swing_engine import TREND_WINDOWS
from desktop import live_account, secrets_store, startup
from pipeline import swing_runner

UI = Path(__file__).with_name("ui")
VERSION = "1.11.0"
NAMES = {
    "BTC-USD": "Bitcoin",
    "ETH-USD": "Ethereum",
    "SOL-USD": "Solana",
    "BNB-USD": "BNB",
    "XRP-USD": "XRP",
    **FUNDS,
}
APP_FILE = Path("app.json")
EVENTS = ("BUY", "EXIT", "BLOCK")
PRICE_FEED = "wss://advanced-trade-ws.coinbase.com"  # Coinbase's public feed; the window listens to it directly
QUIET = ("/api/quit", "/api/switch", "/api/live/check", "/api/update", "/api/coinbase", "/api/replay", "/api/learn", "/api/phone")  # nothing for the trading loop to do


class ResetBody(BaseModel):
    balance: float = Field(ge=100, le=10_000_000)


class SettingsBody(BaseModel):
    markets: list[str] | None = Field(default=None, min_length=1)
    profile: str | None = Field(default=None, pattern="^(steady|trend)$")
    start_with_windows: bool | None = None
    background: bool | None = None
    stay_awake: bool | None = None


class KeysBody(BaseModel):
    key: str = Field(min_length=8, max_length=200)
    secret: str = Field(min_length=8, max_length=200)


def _iso() -> str:
    return pd.Timestamp.now(tz="UTC").isoformat()


class UpdateBody(BaseModel):
    auto: bool | None = None


class ReplayBody(BaseModel):
    start: str = Field(pattern=r"^20\d\d-\d\d-\d\d$")
    end: str = Field(pattern=r"^20\d\d-\d\d-\d\d$")
    profile: str = Field(default="steady", pattern="^(steady|trend)$")
    markets: str = Field(default="all", pattern="^(all|coins)$")


class PhoneBody(BaseModel):
    on: bool


class StartBody(BaseModel):
    confirm: str = ""


def prepare_account() -> None:
    """First start: the ten-market mix. Every start: paper mode, whatever the file says."""
    db.init_db()
    state = db.load_sim_state()
    if not state.get("updated_at"):
        db.reset_sim(10000, FIXED_MIX[0], list(FIXED_MIX))
        db.save_sim_state(running=True, updated_at=_iso())
    db.save_sim_state(execution_mode="SIM", system_status="RUNNING", shutdown_reason="")
    db.update_runtime_config(
        lambda rc: clamp_runtime_config({**rc, "live_session_running": False})
    )


def keep_running(loop, pause: float = 15.0) -> None:
    """Runs a trading loop and starts it again after an unexpected error, for example a locked database."""
    while True:
        try:
            loop()
            return
        except Exception:
            traceback.print_exc()
            print("The trading loop stopped; starting it again", flush=True)
            wake.wait(pause)


def start_engine() -> threading.Thread:
    from pipeline.paper_runner import run_paper_loop

    thread = threading.Thread(target=keep_running, args=(run_paper_loop,), name="mia-engine", daemon=True)
    thread.start()
    return thread


def app_settings() -> dict:
    try:
        return json.loads(APP_FILE.read_text())
    except (OSError, ValueError):
        return {}


def _background() -> dict:
    """`works`: this window can stay beside the clock. `reopen`: an update brought that, but an older window still runs."""
    on = app_settings().get("background", True)
    works = bool(os.getenv("MIA_TRAY"))
    return {"on": bool(on), "works": works, "reopen": bool(os.getenv("MIA_HOSTED")) and "MIA_TRAY" not in os.environ}


def _why(exc: Exception) -> str:
    text = str(exc)
    if "ALPACA_API_KEY" in text:
        return "Stocks, gold and silver need your Alpaca key. Add it in Settings."
    if type(exc).__name__ in ("BadSymbol", "BadRequest"):
        return "Coinbase does not know this coin."
    return "No prices right now. MIA tries again by itself."


def _events(limit: int = 40) -> list[dict]:
    """The latest buys, sales and skipped trades, newest first."""
    conn = db.get_conn()
    try:
        rows = conn.execute(
            "SELECT payload FROM replay_steps WHERE json_extract(payload, '$.action') IN (?, ?, ?)"
            " ORDER BY id DESC LIMIT ?",
            (*EVENTS, limit),
        ).fetchall()
    finally:
        conn.close()
    keep = ("time", "action", "symbol", "price", "reason", "pnl", "size")
    return [{k: e.get(k) for k in keep} for e in (json.loads(r[0]) for r in rows)]


def _overview(engine: threading.Thread | None, live: bool, updater=None) -> dict:
    s = db.load_sim_state()
    rc = s.get("runtime_config") or {}
    snap = rc.get("swing_snapshot") or {}
    book = db.load_swing_book()
    core = {k.split("#")[0] for k in [*book["positions"], *book["orders"]] if k.endswith("#CORE")}
    held = {p["symbol"] for k, p in book["positions"].items() if not k.endswith("#CORE")}
    symbols = list(s.get("symbols") or [])
    shown = [*symbols, *sorted((held | core) - set(symbols))]  # a deselected market stays visible until sold
    resting = {k.split("#")[0]: o for k, o in book["orders"].items() if not k.endswith("#CORE")}
    now = pd.Timestamp(time.time(), unit="s")
    markets = []
    for sym in shown:
        d = snap.get(sym) or {}
        dip = snap.get(sym + "#DIP") or {}
        markets.append(
            {
                "symbol": sym,
                "name": NAMES.get(sym, sym),
                "kind": "fund" if is_fund(sym) else "crypto",
                "open": in_trading_hours(sym, now),
                "held": sym in held,
                "core": sym in core,
                "order": (resting.get(sym) or {}).get("kind"),
                "gap": d.get("trend_gap"),
                "line": d.get("trend_line"),
                "vol": d.get("vol_forecast"),
                "confidence": None
                if d.get("edge_prob") is None
                else round(d["edge_prob"] - (d.get("edge_base") or 0.0), 4),
                "reason": d.get("reason") or "Waiting for the first check",
                "dip": dip.get("reason") if dip.get("action") in ("BUY", "HOLD") else None,
                "bar_date": d.get("bar_date"),
            }
        )
    nav = float(rc.get("swing_nav") or s.get("equity") or 0.0)
    base = float(s.get("starting_capital") or 0.0)
    updated = pd.Timestamp(s["updated_at"]).timestamp() if s.get("updated_at") else 0
    return {
        "version": VERSION,
        "mode": "live" if live else "sim",
        "live": live_account.overview(s, rc, book) if live else None,
        "running": bool(s.get("running")),
        "engine_ok": engine is None or engine.is_alive(),
        "checked": updated,
        "currency": rc.get("live_quote", "EUR") if live else "USD",
        "now": time.time(),
        "nav": nav,
        "base": base,
        "drawdown": s.get("drawdown") or 0.0,
        "invested": s.get("current_exposure") or 0.0,
        "markets": markets,
        "positions": rc.get("sim_open_positions_snapshot") or [] if book["positions"] else [],
        "events": _events(),
        "update": updater.state() if updater else None,
        "learning": {"running": learning.running(), "every_days": learning.EVERY_DAYS, "log": learning.history()[-12:]},
        "check": rc.get("swing_reality_check"),
        "trial": rc.get("trial_result"),
        "phone": phone.state(),
        "background": None if live else _background(),
        "coinbase": None if live else live_account.key_state(),
        "stats": rc.get("swing_stats"),
        "confidence_check": rc.get("swing_confidence_check"),
        "warning": s.get("risk_warning") or "",
        "history": _thin(db.load_nav_history()),
        "settings": {
            "profile": rc.get("swing_profile", "steady"),
            "markets": symbols,
            "all_markets": [
                {"symbol": x, "name": NAMES[x], "kind": "fund" if is_fund(x) else "crypto"}
                for x in (live_account.tradable(rc) if live else FIXED_MIX)
            ],
            "keys": secrets_store.configured(),
            "can_save_keys": secrets_store.available(),
            "start_with_windows": startup.enabled(),
            "can_start_with_windows": startup.available(),
            "stay_awake": bool(app_settings().get("stay_awake")),
        },
    }


def _thin(rows: list[dict], keep: int = 600) -> list[dict]:
    step = max(1, len(rows) // keep)
    out = rows[::step]
    if rows and out[-1] is not rows[-1]:
        out.append(rows[-1])
    return out


def create_app(
    token: str | None = None,
    engine: threading.Thread | None = None,
    on_quit=None,
    live: bool = False,
    other=None,
    updater=None,
    replay=None,
) -> FastAPI:
    """`other` returns the address of the server for the other account, starting it when needed."""
    token = token or secrets.token_urlsafe(24)
    app = FastAPI(title="MIA", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.token = token

    @app.middleware("http")
    async def only_this_window(request: Request, call_next):
        # Other websites open on this computer must not be able to read or steer MIA.
        host = (request.headers.get("host") or "").rsplit(":", 1)[0]
        if host not in ("127.0.0.1", "localhost"):
            return JSONResponse({"detail": "Not allowed"}, status_code=403)
        if request.url.path.startswith("/api/") and not secrets.compare_digest(
            request.headers.get("x-mia") or "", token
        ):
            return JSONResponse({"detail": "Not allowed"}, status_code=403)
        res = await call_next(request)
        if request.method != "GET" and res.status_code < 400 and request.url.path not in QUIET:
            wake.now()  # the trading loop reacts at once instead of at its next check
        res.headers["Cache-Control"] = "no-store"
        res.headers["X-Frame-Options"] = "DENY"
        res.headers["Content-Security-Policy"] = (
            f"default-src 'self'; connect-src 'self' {PRICE_FEED}; img-src 'self' data:; style-src 'self' 'unsafe-inline'"
        )
        return res

    @app.get("/")
    def page() -> HTMLResponse:
        return HTMLResponse((UI / "index.html").read_text("utf-8").replace("{{token}}", token))

    @app.get("/ping")
    def ping() -> dict:
        return {"app": "mia"}

    @app.get("/api/overview")
    def overview() -> dict:
        return _overview(engine, live, updater)

    @app.get("/api/stream")
    async def stream() -> StreamingResponse:
        """One line of JSON whenever something was saved, at the latest every 10 seconds."""

        async def lines():
            # data_version changes when another connection commits. Reading it costs microseconds.
            conn = sqlite3.connect(db.DB_PATH, check_same_thread=False)
            try:
                seen, sent, note = None, 0.0, None
                while True:
                    version = conn.execute("PRAGMA data_version").fetchone()[0]
                    update = (updater.message, updater.ready.is_set()) if updater else None
                    if version != seen or update != note or time.monotonic() - sent > 10:
                        await asyncio.sleep(0.03)  # let commits that belong together arrive together
                        seen, note = conn.execute("PRAGMA data_version").fetchone()[0], update
                        data = await run_in_threadpool(_overview, engine, live, updater)
                        sent = time.monotonic()
                        yield json.dumps(data, default=str) + "\n"
                    await asyncio.sleep(0.05)
            finally:
                conn.close()

        return StreamingResponse(lines(), media_type="application/x-ndjson")

    @app.post("/api/update")
    def update(body: UpdateBody | None = None) -> dict:
        """Saves the update settings, or checks for a new version when nothing is given."""
        if not updater or not updater.available():
            raise HTTPException(400, "Updates work in the installed Windows app only.")
        if body and body.auto is not None:
            updater.set_auto(body.auto)
            return {"ok": True}
        return {"message": updater.check()}

    @app.post("/api/switch")
    def switch() -> dict:
        url = other() if other else None
        if not url:
            raise HTTPException(503, "The other account did not open. Try again, or quit and reopen MIA.")
        return {"url": url}

    @app.get("/api/market/{symbol}")
    def market(symbol: str) -> dict:
        if symbol not in FIXED_MIX:
            raise HTTPException(404, "Unknown market")
        try:
            d = swing_runner._daily(symbol)
        except Exception as exc:
            raise HTTPException(503, f"No prices right now: {exc}") from exc
        c = d["close"].astype(float)
        avg = {n: c.rolling(n).mean() for n in TREND_WINDOWS}
        view = d.index[-180:]
        num = lambda v: None if pd.isna(v) else float(v)  # noqa: E731
        legs = [x for x in db.load_sim_audit_trades(2000) if x["symbol"] == symbol]
        return {
            "symbol": symbol,
            "name": NAMES[symbol],
            "days": [
                {"date": str(t.date()), "close": float(c[t]), **{f"avg{n}": num(a[t]) for n, a in avg.items()}} for t in view
            ],
            "trades": [
                {"date": str(x["timestamp"])[:10], "side": x["action"], "price": x["price"]} for x in reversed(legs)
            ],
        }

    @app.get("/api/chart/{symbol}")
    def chart(symbol: str, span: str = "1D") -> dict:
        from data import chart_data

        if span not in chart_data.RANGES:
            raise HTTPException(400, "Unknown range")
        try:
            return chart_data.candles(symbol, span)
        except chart_data.UnknownSymbol as exc:
            raise HTTPException(404, str(exc)) from exc
        except Exception as exc:
            raise HTTPException(503, _why(exc)) from exc

    @app.get("/api/quote/{symbol}")
    def quote(symbol: str) -> dict:
        from data import chart_data

        try:
            return chart_data.latest(symbol)
        except chart_data.UnknownSymbol as exc:
            raise HTTPException(404, str(exc)) from exc
        except Exception as exc:
            raise HTTPException(503, _why(exc)) from exc

    @app.post("/api/learn")
    def learn() -> dict:
        if not learning.start():
            raise HTTPException(409, "MIA is learning already.")
        return {"ok": True}

    @app.get("/api/replay")
    def replay_state() -> dict:
        if not replay:
            raise HTTPException(404, "Replays run in the SIM account.")
        return replay.state()

    @app.post("/api/replay")
    def replay_start(body: ReplayBody) -> dict:
        if not replay:
            raise HTTPException(404, "Replays run in the SIM account.")
        try:
            first, last = pd.Timestamp(body.start), pd.Timestamp(body.end)
        except ValueError as exc:
            raise HTTPException(400, "Enter two valid dates.") from exc
        if first < pd.Timestamp("2018-01-01") or (last - first).days < 60 or first > pd.Timestamp.now() - pd.Timedelta(days=60):
            raise HTTPException(400, "Choose at least two months, starting in 2018 or later.")
        if not replay.start(body.start, body.end, body.profile, body.markets):
            raise HTTPException(409, "A replay is already running.")
        return {"ok": True}

    @app.delete("/api/replay")
    def replay_stop() -> dict:
        if replay:
            replay.stop()
        return {"ok": True}

    @app.get("/api/trades")
    def trades() -> list[dict]:
        rows = []
        # Every sale writes one trade and one SELL leg in the same transaction, so the lists line up.
        sold = [x["timestamp"] for x in db.load_sim_audit_trades(5000) if x["action"] == "SELL"]
        for i, t in enumerate(db.load_sim_trades(1000)):
            rows.append(
                {
                    "opened": t["timestamp"],
                    "sold": sold[i] if i < len(sold) else None,
                    "symbol": t["symbol"],
                    "name": NAMES.get(t["symbol"], t["symbol"]),
                    "strategy": t["strategy"],
                    "entry": t["entry"],
                    "exit": t["exit"],
                    "fees": t["fees"],
                    "pnl": t["pnl"],
                    "features": t.get("features_json"),
                }
            )
        return rows

    @app.post("/api/start")
    def start(body: StartBody | None = None) -> dict:
        if live:
            live_account.require_ready()
            if body is None or body.confirm.strip().upper() != "LIVE":
                raise HTTPException(400, "Type LIVE to start trading with real money.")

        def go(rc: dict) -> dict:
            if rc.get("live_loss_stop") and not live:  # the paper account goes on from what is left
                left = float(rc.get("swing_nav") or 0.0) + float(rc.get("cumulative_withdrawals") or 0.0)
                rc = {**rc, "loss_base": left}
            return {**rc, "user_stop_requested": False, "live_loss_stop": False, "live_sell_all": False}

        db.update_runtime_config(go)
        db.save_sim_state(running=True, system_status="RUNNING", shutdown_reason="")
        return {"ok": True}

    @app.post("/api/stop")
    def stop() -> dict:
        db.update_runtime_config(lambda rc: {**rc, "user_stop_requested": True})
        db.save_sim_state(running=False)
        phone.offline_soon(cancel=True)
        return {"ok": True}

    @app.post("/api/phone")
    def phone_switch(body: PhoneBody) -> dict:
        if live:
            raise HTTPException(400, "Switch phone messages on in the SIM account. They then cover LIVE too.")
        return phone.switch(body.on)

    @app.post("/api/phone/test")
    def phone_test() -> dict:
        if not phone.channel():
            raise HTTPException(400, "Switch phone messages on first.")
        try:
            phone.send("MIA", "Test message. MIA can reach your phone.")
        except Exception as exc:
            raise HTTPException(503, "The message could not be sent. Try again in a minute.") from exc
        return {"ok": True}

    @app.post("/api/reset")
    def reset(body: ResetBody) -> dict:
        if live:
            raise HTTPException(400, "The LIVE account cannot be started over.")
        s = db.load_sim_state()
        rc = s.get("runtime_config") or {}
        symbols, running = s.get("symbols") or list(FIXED_MIX), bool(s.get("running"))
        db.reset_sim(round(body.balance, 2), symbols[0], symbols)
        db.update_runtime_config(lambda _: clamp_runtime_config({"swing_profile": rc.get("swing_profile", "steady")}))
        db.save_sim_state(running=running, updated_at=_iso())
        return {"ok": True}

    @app.post("/api/settings")
    def settings(body: SettingsBody) -> dict:
        if body.markets is not None:
            allowed = live_account.tradable(db.load_sim_state().get("runtime_config") or {}) if live else FIXED_MIX
            chosen = [x for x in allowed if x in body.markets]
            if not chosen:
                raise HTTPException(400, "Keep at least one market selected.")
            if not live and not any(x in CRYPTO_MIX for x in chosen) and not secrets_store.configured():
                raise HTTPException(400, "Funds need price keys first. Keep at least one coin selected.")
            db.save_sim_state(symbols=chosen)
        if body.profile is not None:
            db.update_runtime_config(lambda rc: clamp_runtime_config({**rc, "swing_profile": body.profile}))
        if body.start_with_windows is not None:
            startup.set_enabled(body.start_with_windows)
        if body.background is not None:
            APP_FILE.write_text(json.dumps({**app_settings(), "background": body.background}))  # the window reads it when it is closed
        if body.stay_awake is not None:
            APP_FILE.write_text(json.dumps({**app_settings(), "stay_awake": body.stay_awake}))
        return {"ok": True}

    @app.post("/api/keys")
    def keys(body: KeysBody) -> dict:
        from data import fund_candles

        old = {n: os.environ.get(n) for n in secrets_store.NAMES}
        os.environ.update(zip(secrets_store.NAMES, (body.key.strip(), body.secret.strip())))
        fund_candles.clear_cache()
        try:
            fund_candles.load_fund_ohlcv("SPY", "1d", 5)
        except Exception as exc:
            for n, v in old.items():
                os.environ.pop(n, None) if v is None else os.environ.update({n: v})
            fund_candles.clear_cache()
            why = "Alpaca did not accept these keys" if "401" in str(exc) or "403" in str(exc) else "Could not reach Alpaca"
            raise HTTPException(400, f"{why}. Nothing was saved.") from exc
        try:
            secrets_store.save(body.key.strip(), body.secret.strip())
        except OSError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"ok": True}

    @app.delete("/api/keys")
    def forget_keys() -> dict:
        from data import fund_candles

        secrets_store.clear()
        fund_candles.clear_cache()
        return {"ok": True}

    @app.post("/api/quit")
    def quit_app() -> dict:
        if on_quit:
            threading.Timer(0.4, on_quit).start()
        return {"ok": True}

    if live:
        live_account.add_routes(app)
    else:
        live_account.add_key_routes(app)
    app.mount("/ui", StaticFiles(directory=UI), name="ui")
    return app
