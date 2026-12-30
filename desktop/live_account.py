"""Setting up and steering the LIVE account: key check, spending limit, start, sell everything."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from core import persistence as db
from core import trial
from core.config_runtime import clamp_runtime_config
from core.markets import CRYPTO_MIX
from desktop import secrets_store
from execution.coinbase_live import CoinbaseLive, Rejected, Unclear, clean_secret

READY = Path("ready")  # tells the main program to open the LIVE account at start
FIRST_LIMIT = 200.0  # until the SIM trial is passed; below this, some coins are too small to trade
_broker: CoinbaseLive | None = None


class KeyBody(BaseModel):
    key: str = Field(min_length=8, max_length=400)
    secret: str = Field(min_length=20, max_length=4000)
    quote: str = Field(pattern="^(EUR|USDC|USD|GBP)$")


class CheckBody(BaseModel):
    """Without a key, the one saved in Settings is used."""

    key: str | None = Field(default=None, min_length=8, max_length=400)
    secret: str | None = Field(default=None, min_length=20, max_length=4000)
    quote: str = Field(pattern="^(EUR|USDC|USD|GBP)$")


class SetupBody(CheckBody):
    budget: float = Field(ge=20, le=100_000)
    max_loss: float = Field(ge=0.02, le=0.9)


class LimitBody(BaseModel):
    budget: float = Field(ge=20, le=100_000)


def _iso() -> str:
    return pd.Timestamp.now(tz="UTC").isoformat()


def highest_limit() -> float | None:
    """Real money grows in steps: a small first limit, and more only after the SIM trial (one folder above) is passed."""
    return None if trial.passed(Path("..")) else FIRST_LIMIT


def _allow(budget: float) -> None:
    top = highest_limit()
    if top and budget > top:
        raise HTTPException(400, f"Until MIA has passed the SIM trial, the limit is at most {top:.0f}. See the trial in the SIM settings.")


def prepare() -> None:
    db.init_db()
    if not db.load_sim_state().get("updated_at"):
        db.reset_sim(0, CRYPTO_MIX[0], list(CRYPTO_MIX))
        db.save_sim_state(running=False, execution_mode="LIVE", updated_at=_iso())


def connect() -> CoinbaseLive | None:
    """The broker for the trading loop, or None until setup is complete."""
    global _broker
    if _broker is None and READY.exists():
        k = secrets_store.read(secrets_store.COINBASE)
        if k:
            _broker = CoinbaseLive(k["key"], k["secret"], k["quote"])
    return _broker


def require_ready() -> None:
    if not READY.exists() or connect() is None:
        raise HTTPException(400, "Set up the LIVE account first.")


def tradable(rc: dict) -> tuple[str, ...]:
    return tuple(rc.get("live_markets") or CRYPTO_MIX)


def overview(state: dict, rc: dict, book: dict) -> dict[str, Any]:
    return {
        "ready": READY.exists(),
        "saved_key": secrets_store.COINBASE.exists(),
        "quote": rc.get("live_quote", "EUR"),
        "limit": state.get("starting_capital") or 0.0,
        "highest_limit": highest_limit(),
        "max_loss": rc.get("live_max_loss", 0.2),
        "loss_stop": bool(rc.get("live_loss_stop")),
        "selling": bool(rc.get("live_sell_all")),
        "waiting": len(book["orders"]),
        "holding": len(book["positions"]),
    }


def _check(body: KeyBody, client: Any = None) -> tuple[CoinbaseLive, dict]:
    """Reads the account and previews one order. Buys and sells nothing."""
    try:
        broker = CoinbaseLive(body.key, clean_secret(body.secret), body.quote, client=client)
        may = broker.permissions()
        if may["can_transfer"]:
            raise HTTPException(
                400, "This key can also move money out of Coinbase. MIA never needs that. Create a key with View and Trade only."
            )
        if not may["can_trade"] or not may["can_view"]:
            raise HTTPException(400, "This key cannot trade. Create a key with View and Trade permission.")
        products = broker.load_products()
        if not products:
            raise HTTPException(400, f"None of MIA's coins can be traded in {body.quote} on this account. Try another currency.")
        cash = broker.balances().get(body.quote, {}).get("available", 0.0)
        warning = None
        try:
            sym, p = next(iter(products.items()))
            from data.candles import load_ohlcv

            last = float(load_ohlcv(f"{sym.split('-')[0]}/{body.quote}", "1m", 5)["close"].iloc[-1])
            broker.preview(sym, "buy", max(float(p["base_min"]) * 2, float(p["quote_min"]) * 2 / last), last)
        except Rejected as exc:
            warning = f"Coinbase's answer to a test preview: {exc}"
    except HTTPException:
        raise
    except Rejected as exc:
        raise HTTPException(400, f"Coinbase did not accept this key: {exc}") from exc
    except Unclear as exc:
        raise HTTPException(503, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(400, "This does not look like a Coinbase key. Copy both parts again.") from exc
    return broker, {"cash": round(cash, 2), "coins": [x.split("-")[0] for x in products], "warning": warning}


def _with_key(body: CheckBody, file: Path = secrets_store.COINBASE) -> KeyBody:
    if body.key and body.secret:
        return KeyBody(key=body.key, secret=body.secret, quote=body.quote)
    saved = secrets_store.read(file)
    if not saved:
        raise HTTPException(400, "Enter your Coinbase key first.")
    return KeyBody(key=saved["key"], secret=saved["secret"], quote=body.quote)


def _save_key(body: KeyBody, file: Path = secrets_store.COINBASE) -> None:
    try:
        file.parent.mkdir(exist_ok=True)
        secrets_store.write(file, {"key": body.key.strip(), "secret": clean_secret(body.secret), "quote": body.quote})
    except OSError as exc:
        raise HTTPException(400, str(exc)) from exc


# ---- the Coinbase box in the SIM account's settings. It only keeps the key ready for LIVE.
LIVE = Path("live")


def key_state() -> dict[str, Any]:
    return {"saved": (LIVE / secrets_store.COINBASE).exists(), "used": (LIVE / READY).exists()}


def add_key_routes(app: FastAPI) -> None:
    file = LIVE / secrets_store.COINBASE

    @app.post("/api/coinbase")
    def save_key(body: CheckBody) -> dict:
        """Checks a new key and saves it, or checks the saved one again. Buys and sells nothing."""
        if body.key and (LIVE / READY).exists():
            raise HTTPException(400, "LIVE is using a key. Remove it in the LIVE settings before you change it.")
        full = _with_key(body, file)
        found = _check(full)[1]
        if body.key:
            _save_key(full, file)
        return found

    @app.delete("/api/coinbase")
    def forget_key() -> dict:
        if (LIVE / READY).exists():
            raise HTTPException(400, "LIVE is using this key. Remove it in the LIVE settings.")
        file.unlink(missing_ok=True)
        return {"ok": True}


def add_routes(app: FastAPI) -> None:
    @app.post("/api/live/check")
    def check(body: CheckBody) -> dict:
        return _check(_with_key(body))[1]

    @app.post("/api/live/setup")
    def setup(body: SetupBody) -> dict:
        global _broker
        book = db.load_swing_book()
        if READY.exists() or book["positions"] or book["orders"]:
            raise HTTPException(400, "The LIVE account is already set up.")
        _allow(body.budget)
        full = _with_key(body)
        broker, found = _check(full)
        if body.budget > found["cash"]:
            raise HTTPException(400, f"Only {found['cash']:.2f} {body.quote} is available on Coinbase. Choose a lower limit.")
        _save_key(full)
        coins = list(broker.products)
        db.reset_sim(round(body.budget, 2), coins[0], coins)
        db.update_runtime_config(
            lambda _: {
                **clamp_runtime_config({"live_max_loss": body.max_loss}),
                "live_quote": body.quote,
                "live_markets": coins,
            }
        )
        db.save_sim_state(running=False, execution_mode="LIVE", updated_at=_iso())
        _broker = broker
        READY.write_text("1")
        return {"ok": True}

    @app.post("/api/live/sell-all")
    def sell_all() -> dict:
        require_ready()
        db.update_runtime_config(lambda rc: {**rc, "live_sell_all": True})
        db.save_sim_state(running=True)
        return {"ok": True}

    @app.post("/api/live/limit")
    def limit(body: LimitBody) -> dict:
        require_ready()
        s = db.load_sim_state()
        change = round(body.budget - float(s["starting_capital"]), 2)
        free = float(s["equity"]) - float(s.get("current_exposure") or 0.0)
        if change < 0 and free + change < 0:
            raise HTTPException(400, "That is less than MIA has invested. Sell first, or choose a higher limit.")
        if change > 0:
            _allow(body.budget)
            try:
                quote = (s.get("runtime_config") or {}).get("live_quote", "EUR")
                cash = connect().balances().get(quote, {}).get("available", 0.0)
            except (Rejected, Unclear) as exc:
                raise HTTPException(503, str(exc)) from exc
            if max(free, 0.0) + change > cash:
                raise HTTPException(400, f"Coinbase has only {cash:.2f} {quote} available.")
        db.save_sim_state(equity_delta=change, starting_capital_delta=change, peak_equity=0.0)
        return {"ok": True}

    @app.post("/api/live/forget")
    def forget() -> dict:
        global _broker
        book = db.load_swing_book()
        if book["positions"] or book["orders"]:
            raise HTTPException(400, "MIA still holds coins or has waiting orders. Sell everything first.")
        db.save_sim_state(running=False)
        secrets_store.COINBASE.unlink(missing_ok=True)
        READY.unlink(missing_ok=True)
        _broker = None
        return {"ok": True}
