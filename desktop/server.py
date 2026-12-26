"""
Local server behind the MIA window. It answers only the MIA window on this computer.

One server per account: SIM (paper) and LIVE (real money on Coinbase) run as separate processes with
separate databases. LIVE starts only after the user has saved a key, set a limit and typed LIVE.
"""

from __future__ import annotations

import os
import secrets
import threading
import traceback
import time
from pathlib import Path

import pandas as pd
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from core import persistence as db
from core.config_runtime import clamp_runtime_config
from core.markets import CRYPTO_MIX, FIXED_MIX, FUNDS, in_trading_hours, is_fund
from core.swing_engine import TREND_WINDOWS
from desktop import live_account, secrets_store, startup
from pipeline import swing_runner

UI = Path(__file__).with_name("ui")
VERSION = "1.2.0"
NAMES = {
    "BTC-USD": "Bitcoin",
    "ETH-USD": "Ethereum",
    "SOL-USD": "Solana",
    "BNB-USD": "BNB",
    "XRP-USD": "XRP",
    **FUNDS,
}
EVENTS = ("BUY", "EXIT", "BLOCK")


class ResetBody(BaseModel):
    balance: float = Field(ge=100, le=10_000_000)


class SettingsBody(BaseModel):
    markets: list[str] | None = Field(default=None, min_length=1)
    profile: str | None = Field(default=None, pattern="^(steady|trend)$")
    start_with_windows: bool | None = None


class KeysBody(BaseModel):
    key: str = Field(min_length=8, max_length=200)
    secret: str = Field(min_length=8, max_length=200)


def _iso() -> str:
    return pd.Timestamp.now(tz="UTC").isoformat()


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
        lambda rc: clamp_runtime_config({**rc, "swing_enabled": True, "live_session_running": False})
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
            time.sleep(pause)


def start_engine() -> threading.Thread:
    from pipeline.sim_runner import run_sim_loop

    thread = threading.Thread(target=keep_running, args=(run_sim_loop,), name="mia-engine", daemon=True)
    thread.start()
    return thread


def _overview(engine: threading.Thread | None, live: bool) -> dict:
    s = db.load_sim_state()
    rc = s.get("runtime_config") or {}
    snap = rc.get("swing_snapshot") or {}
    book = db.load_swing_book()
    held = {p["symbol"] for p in book["positions"].values()}
    symbols = list(s.get("symbols") or [])
    shown = [*symbols, *sorted(held - set(symbols))]  # a deselected market stays visible until sold
    resting = {k.split("#")[0]: o for k, o in book["orders"].items()}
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
                "order": (resting.get(sym) or {}).get("kind"),
                "gap": d.get("trend_gap"),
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
    events = [
        {k: e.get(k) for k in ("time", "action", "symbol", "price", "reason", "pnl", "size")}
        for e in db.load_replay_steps(5000)
        if e.get("action") in EVENTS
    ][-40:]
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
        "positions": rc.get("sim_open_positions_snapshot") or [] if held else [],
        "events": list(reversed(events)),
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
        },
    }


def _thin(rows: list[dict], keep: int = 600) -> list[dict]:
    step = max(1, len(rows) // keep)
    out = rows[::step]
    if rows and out[-1] is not rows[-1]:
        out.append(rows[-1])
    return out


def create_app(
    token: str | None = None, engine: threading.Thread | None = None, on_quit=None, live: bool = False, other=None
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
        res.headers["Cache-Control"] = "no-store"
        res.headers["X-Frame-Options"] = "DENY"
        res.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'"
        return res

    @app.get("/")
    def page() -> HTMLResponse:
        return HTMLResponse((UI / "index.html").read_text("utf-8").replace("{{token}}", token))

    @app.get("/ping")
    def ping() -> dict:
        return {"app": "mia"}

    @app.get("/api/overview")
    def overview() -> dict:
        return _overview(engine, live)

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
        db.update_runtime_config(
            lambda rc: {**rc, "user_stop_requested": False, "live_loss_stop": False, "live_sell_all": False}
        )
        db.save_sim_state(running=True, system_status="RUNNING", shutdown_reason="")
        return {"ok": True}

    @app.post("/api/stop")
    def stop() -> dict:
        db.update_runtime_config(lambda rc: {**rc, "user_stop_requested": True})
        db.save_sim_state(running=False)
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
    app.mount("/ui", StaticFiles(directory=UI), name="ui")
    return app
